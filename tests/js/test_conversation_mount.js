"use strict";

// Execute the shipped helpers, composer and controller against small DOM/Frappe
// boundaries. This checks tab ownership and lifecycle, not browser geometry.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const sourceDir = path.join(__dirname, "../../ipsol_rfq_manager/public/js");
const sources = ["conversation_ui.js", "conversation_email_renderer.js", "conversation_composer.js", "conversation_reminders.js", "unified_conversations.js"]
    .map(name => ({name, source: fs.readFileSync(path.join(sourceDir, name), "utf8")}));

class Element {
    constructor(tag = "div", attributes = {}) {
        this.tag = tag;
        this.attributes = attributes;
        this.classes = new Set((attributes.class || "").split(/\s+/).filter(Boolean));
        this.children = [];
        this.parent = null;
        this.textValue = "";
        this.hidden = false;
        this.events = new Map();
        this.properties = {};
        this.dataset = {};
    }
    contains(other) {return this === other || this.children.some(child => child.contains(other));}
    visible() {return !this.hidden && (!this.parent || this.parent.visible());}
    text() {return this.textValue + this.children.map(child => child.text()).join("");}
}

function harness({enabled = true, roles = ["System Manager"], response} = {}) {
    const root = new Element("main");
    function matches(element, selector) {
        if (selector.endsWith(":visible")) return element.visible() && matches(element, selector.slice(0, -8));
        const not = selector.match(/:not\(([^)]+)\)$/);
        if (not) return !matches(element, not[1]) && matches(element, selector.slice(0, not.index));
        const attrs = [...selector.matchAll(/\[([\w-]+)(?:=['"]?([^'"\]]+)['"]?)?\]/g)];
        for (const [, name, value] of attrs) {
            const current = name === "open" ? element.open : element.attributes[name];
            if (value === undefined ? !current : current !== value) return false;
        }
        selector = selector.replace(/\[[^\]]+\]/g, "");
        const [tag, ...classes] = selector.split(".");
        return (!tag || tag === element.tag) && classes.every(name => element.classes.has(name));
    }
    function descendants(element) {return element.children.flatMap(child => [child, ...descendants(child)]);}
    function detach(element) {
        if (element.parent) element.parent.children = element.parent.children.filter(child => child !== element);
        element.parent = null;
    }
    class Query {
        constructor(elements) {this.elements = elements; this.length = elements.length; elements.forEach((el, i) => {this[i] = el;});}
        appendTo(target) {$(target).append(this); return this;}
        prependTo(target) {
            const parent = $(target)[0];
            this.elements.forEach(element => {detach(element); element.parent = parent; parent.children.unshift(element);});
            return this;
        }
        append(value) {
            const children = value instanceof Query ? value.elements : [value];
            this.elements.forEach(parent => children.forEach(child => {detach(child); child.parent = parent; parent.children.push(child);}));
            return this;
        }
        empty() {this.elements.forEach(element => {element.children.forEach(child => {child.parent = null;}); element.children = []; element.textValue = "";}); return this;}
        remove() {this.elements.forEach(detach); return this;}
        find(selector) {
            const parts = selector.split(/\s+/);
            let found = this.elements;
            for (const part of parts) found = found.flatMap(descendants).filter(element => matches(element, part));
            return new Query([...new Set(found)]);
        }
        first() {return new Query(this.elements.slice(0, 1));}
        text(value) {
            if (value === undefined) return this.elements.map(element => element.text()).join("");
            this.empty(); this.elements.forEach(element => {element.textValue = String(value);}); return this;
        }
        html(value) {return this.text(value);}
        addClass(value) {this.elements.forEach(element => value.split(/\s+/).filter(Boolean).forEach(name => element.classes.add(name))); return this;}
        removeClass(value) {this.elements.forEach(element => value.split(/\s+/).forEach(name => element.classes.delete(name))); return this;}
        attr(name, value) {
            if (value === undefined) return this.elements[0]?.attributes[name];
            this.elements.forEach(element => {element.attributes[name] = value;}); return this;
        }
        prop(name, value) {
            if (value === undefined) return this.elements[0]?.[name];
            this.elements.forEach(element => {element[name] = value;}); return this;
        }
        val(value) {
            if (value === undefined) return this.elements[0]?.value;
            this.elements.forEach(element => {element.value = value;}); return this;
        }
        data(name, value) {
            if (value === undefined) return this.elements[0]?.dataset[name];
            this.elements.forEach(element => {element.dataset[name] = value;}); return this;
        }
        css() {return this;}
        hide() {return this.toggle(false);}
        show() {return this.toggle(true);}
        toggle(show) {this.elements.forEach(element => {element.hidden = !show;}); return this;}
        is(selector) {return this.elements.some(element => selector === ":visible" ? element.visible() : matches(element, selector));}
        on(name, handler) {this.elements.forEach(element => {const list = element.events.get(name) || []; list.push(handler); element.events.set(name, list);}); return this;}
        one(name, handler) {return this.on(name, handler);}
        off(name) {this.elements.forEach(element => {for (const key of element.events.keys()) if (name.startsWith(".") ? key.includes(name) : key === name) element.events.delete(key);}); return this;}
        async trigger(name) {
            for (const element of this.elements) {
                const event = {preventDefault() {}, stopPropagation() {}};
                for (const [key, handlers] of element.events) if (key === name || key.split(".")[0] === name) for (const handler of handlers) await handler.call(element, event);
            }
            return this;
        }
    }
    function $(value) {
        if (value instanceof Query) return value;
        if (value instanceof Element) return new Query([value]);
        if (typeof value === "string" && value.startsWith("<")) {
            const tag = value.match(/^<(\w+)/)[1], attributes = {};
            for (const match of value.matchAll(/([\w-]+)=['"]([^'"]*)['"]/g)) attributes[match[1]] = match[2];
            return new Query([new Element(tag, attributes)]);
        }
        if (typeof value === "string") return new Query(descendants(root).filter(element => matches(element, value)));
        return new Query([]);
    }
    const handlers = new Map(), timers = new Map(), realtime = new Set(), routeHandlers = [], calls = [], dialogs = [], messages = [], renderedEmails = [];
    let nextTimer = 0;
    const emptyHeaders = {rows: [], counts: {unread: 0, today: 0}, has_more: false, side: "customer", can_write: true};
    class Dialog {
        constructor(config) {
            this.config = config; this.values = {}; this.fields_dict = {};
            this.$wrapper = $("<div class='modal'>").appendTo(root); this.primary = $("<button>").appendTo(this.$wrapper);
            for (const field of config.fields) {
                this.values[field.fieldname] = field.default ?? "";
                this.fields_dict[field.fieldname] = {df: field, $wrapper: $("<div>").appendTo(this.$wrapper)};
            }
            dialogs.push(this);
        }
        get_value(name) {return this.values[name];}
        async set_value(name, value) {this.values[name] = value; await this.fields_dict[name]?.df.onchange?.();}
        get_primary_btn() {return this.primary;}
        show() {this.$wrapper.show();}
        hide() {this.$wrapper.hide();}
        async send() {return this.config.primary_action({...this.values});}
    }
    const runtime = {
        window: {location: {hash: ""}},
        document: {hidden: false, createTextNode(text) {const node = new Element("#text"); node.textValue = text; return node;}},
        $, console, setTimeout,
        __(text, values) {return (values || []).reduce((value, replacement, index) => value.replace(`{${index}}`, replacement), text);},
        setInterval(callback) {const id = ++nextTimer; timers.set(id, callback); return id;},
        clearInterval(id) {timers.delete(id);},
        frappe: {
            boot: {ipsol_customer_conversation_app: enabled}, user_roles: roles,
            router: {on(event, callback) {routeHandlers.push(callback);}},
            realtime: {on(event, callback) {realtime.add(callback);}, off(event, callback) {realtime.delete(callback);}},
            ui: {Dialog, form: {on(doctype, events) {const rows = handlers.get(doctype) || []; rows.push(events); handlers.set(doctype, rows);}}},
            msgprint(message) {messages.push(message);}, show_alert(message) {messages.push(message);},
            utils: {get_form_link(doctype, name) {return `/app/${doctype}/${name}`;}},
            async call(options) {
                calls.push(options);
                if (response) return response(options, calls.length);
                return {message: options.method.endsWith("supplier_tiles") ? [] : emptyHeaders};
            },
        },
    };
    runtime.window.frappe = runtime.frappe;
    // The iframe renderer has its own real-DOM suite. This boundary lets these
    // tests focus on controller permissions, document identity and lifecycle.
    runtime.window.ipsol_email_renderer = {
        render(container, raw, options) {
            renderedEmails.push({container, raw, options});
            $(container).text("Formatted email frame");
            return {hasQuoted: false, hasExternalImages: false};
        },
        disposeAll() {},
        hasSelection() {return false;},
    };
    vm.createContext(runtime);
    const evaluate = () => {for (const {name, source} of sources) vm.runInContext(source, runtime, {filename: name});};
    evaluate();
    function form({legacy = false, canonical = true, legacyType = "HTML", legacyTabType = "Tab Break", legacyWrongTab = false,
        legacyBusiness = false, legacyHidden = false, canonicalBusiness = false, sectionMissing = false, sectionWrongTab = false,
        sectionWrongOwner = false, columns = 1, doctype = "Opportunity", name = "TEST-1", isNew = false, activeTab = "canonical"} = {}) {
        const wrapper = $("<div class='form-layout'>").appendTo(root), tabs = [], fields = {}, toggles = [];
        const isCustomer = ["Lead", "Opportunity", "Quotation", "Sales Order", "Delivery Note", "Sales Invoice"].includes(doctype);
        const canonicalLabel = isCustomer ? "Customer Conversation" : doctype === "Request for Quotation" ? "Supplier Conversations" : "Supplier Conversation";
        function tab(fieldname, label, fieldtype = "Tab Break") {
            const tabLink = $("<li>").appendTo(wrapper), link = $("<button class='nav-link'>").text(label).appendTo(tabLink);
            const value = {df: {fieldname, fieldtype, label, hidden: 0}, label, tab_link: tabLink, wrapper: $("<div class='tab-pane'>").appendTo(wrapper)};
            value.set_active = () => {tabs.forEach(other => other.wrapper.toggle(other === value)); runtime.window.location.hash = "#" + fieldname;};
            link.on("click", () => value.set_active()); tabs.push(value); return value;
        }
        function section(fieldname, parentTab, columnCount = 1) {
            const value = {df: {fieldname, fieldtype: "Section Break", hidden: 0}, wrapper: $("<div class='form-section'>").appendTo(parentTab.wrapper), columns: []};
            value.body = $("<div class='section-body'>").appendTo(value.wrapper);
            for (let index = 0; index < columnCount; index++) value.columns.push({wrapper: $("<div class='form-column'>").appendTo(value.body)});
            return fields[fieldname] = value;
        }
        function field(fieldname, fieldtype, parentTab, parentSection) {
            const value = {df: {fieldname, fieldtype, hidden: 0}, tab: parentTab, section: parentSection,
                $wrapper: $("<div>").appendTo(parentSection ? parentSection.columns[0].wrapper : parentTab.wrapper)};
            return fields[fieldname] = value;
        }
        const details = tab("__details", "Details"), detailsSection = section("standard_details_section", details, 2);
        field("custom_business_notes", "HTML", details, detailsSection).$wrapper.text("Preserve business notes");
        field("custom_customer_rfq_number", "Data", details, detailsSection).$wrapper.text("CUSTOMER-REFERENCE");
        const items = tab("items_tab", "Items"); section("items_section", items);
        let oldTab, legacyField;
        if (legacy) {
            oldTab = tab(isCustomer ? "custom_customer_conversation" : "custom_supplier_conversations", canonicalLabel, legacyTabType);
            oldTab.df.hidden = legacyHidden ? 1 : 0;
            legacyField = field(isCustomer ? "custom_customer_email_threads" : "custom_supplier_email_threads", legacyType, legacyWrongTab ? details : oldTab);
            legacyField.$wrapper.text("Existing legacy controller");
            if (legacyBusiness) field("custom_legacy_business_reference", "Data", oldTab).$wrapper.text("PRESERVE LEGACY REFERENCE");
        }
        let canonicalTab;
        if (canonical) {
            canonicalTab = tab("ipsol_conversation_tab", canonicalLabel);
            const ownSection = sectionMissing ? null : section("ipsol_conversation_section", sectionWrongTab ? details : canonicalTab, columns);
            field("ipsol_conversation", "HTML", canonicalTab, sectionWrongOwner ? detailsSection : ownSection);
            if (canonicalBusiness) field("custom_wrongly_inserted_business_field", "Data", canonicalTab, ownSection).$wrapper.text("BUSINESS VALUE");
        }
        const frm = {
            doctype, doc: {name, docstatus: 0}, fields_dict: fields, layout: {tabs, wrapper},
            is_new() {return isNew;}, is_dirty() {return false;},
            toggle_display(fieldname, show) {
                toggles.push([fieldname, show]);
                const value = fields[fieldname] || tabs.find(item => item.df.fieldname === fieldname);
                if (value) {value.df.hidden = show ? 0 : 1; (value.$wrapper || value.wrapper).toggle(show);}
            },
        };
        (activeTab === "legacy" && oldTab ? oldTab : activeTab === "details" ? details : canonicalTab || details).set_active();
        runtime.window.cur_frm = frm;
        return {frm, fields, tabs, wrapper, toggles, oldTab, legacyField, canonicalTab, details, items};
    }
    const flush = () => new Promise(resolve => setImmediate(resolve));
    const refresh = async value => {
        runtime.window.cur_frm = value.frm;
        for (const handler of handlers.get(value.frm.doctype)) handler.refresh(value.frm);
        await flush();
    };
    return {runtime, $, root, handlers, timers, realtime, routeHandlers, calls, dialogs, messages, renderedEmails, evaluate, form, refresh, flush, emptyHeaders};
}

test("canonical host owns conversations; standard Details wording and business fields remain intact", async () => {
    const env = harness(), page = env.form({legacy: true, activeTab: "legacy"});
    await env.refresh(page);
    assert.equal(typeof env.runtime.window.ipsol_conversation_ui.section, "function");
    assert.equal(typeof env.runtime.window.ipsol_conversation_composer, "function");
    assert.equal(typeof env.runtime.window.ipsol_conversation_reminders, "function");
    assert.equal(page.fields.ipsol_conversation.$wrapper.find(".ipsol-conversations").length, 1);
    assert.equal(page.legacyField.$wrapper.find(".ipsol-conversations").length, 0);
    assert.equal(page.legacyField.$wrapper.text(), "Existing legacy controller");
    assert.equal(page.legacyField.df.hidden, 1);
    assert.equal(page.oldTab.df.hidden, 1);
    assert.equal(page.details.label, "Details");
    assert.equal(page.details.tab_link.find(".nav-link").text(), "Details");
    assert.equal(page.items.label, "Items");
    assert.equal(page.canonicalTab.label, "Customer Conversation");
    assert.equal(page.fields.custom_customer_rfq_number.df.hidden, 0);
    assert.equal(page.fields.custom_customer_rfq_number.$wrapper.text(), "CUSTOMER-REFERENCE");
    assert.equal(page.fields.custom_business_notes.$wrapper.text(), "Preserve business notes");
    assert.equal(env.runtime.window.location.hash, "#ipsol_conversation_tab");
    assert.equal(env.calls[0].method, "ipsol_rfq_manager.unified_conversations.headers");
    assert.equal(env.calls[0].args.name, "TEST-1");
    assert.match(page.fields.ipsol_conversation.$wrapper.text(), /Compose Email.*Search more.*Refresh/);
    assert.doesNotMatch(page.wrapper.text(), /Conversation Settings/);
});

test("all eleven document types mount in a separate one-column conversation section", async () => {
    const doctypes = ["Lead", "Opportunity", "Quotation", "Sales Order", "Delivery Note", "Sales Invoice", "Request for Quotation", "Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice"];
    for (const doctype of doctypes) {
        const env = harness(), page = env.form({doctype}); await env.refresh(page);
        const host = page.fields.ipsol_conversation, section = page.fields.ipsol_conversation_section;
        assert.equal(host.$wrapper.find(".ipsol-conversations").length, 1, doctype);
        assert.equal(host.section, section); assert.equal(section.columns.length, 1);
        assert.ok(page.canonicalTab.wrapper[0].contains(section.wrapper[0]));
        assert.ok(section.wrapper[0].contains(host.$wrapper[0]));
        assert.equal(page.details.label, "Details");
        assert.equal(page.details.df.hidden, 0);
        if (doctype === "Request for Quotation") assert.equal(page.canonicalTab.label, "Supplier Conversations");
        if (doctype === "Quotation") assert.match(host.$wrapper.text(), /Send Quotation by Email/);
    }
});

test("legacy tabs containing business fields are retained with their original wording", async () => {
    for (const doctype of ["Opportunity", "Request for Quotation"]) {
        const env = harness(), page = env.form({doctype, legacy: true, legacyBusiness: true});
        const oldLabel = page.oldTab.label; await env.refresh(page);
        assert.equal(page.oldTab.df.hidden, 0);
        assert.equal(page.oldTab.label, oldLabel);
        assert.equal(page.fields.custom_legacy_business_reference.df.hidden, 0);
        assert.equal(page.fields.custom_legacy_business_reference.$wrapper.text(), "PRESERVE LEGACY REFERENCE");
        assert.equal(page.legacyField.df.hidden, 1);
    }
});

test("similarly named legacy fields of the wrong type or wrong tab are never hidden", async () => {
    for (const options of [{legacyType: "Data"}, {legacyTabType: "Section Break"}, {legacyWrongTab: true}]) {
        const env = harness(), page = env.form({legacy: true, ...options}); await env.refresh(page);
        assert.equal(page.legacyField.$wrapper.text(), "Existing legacy controller");
        assert.equal(page.legacyField.df.hidden, 0);
        assert.equal(page.oldTab.df.hidden, 0);
        assert.equal(page.fields.ipsol_conversation.$wrapper.find(".ipsol-conversations").length, 1);
    }
});

test("missing or malformed canonical layout preserves business fields and shows migration guidance", async () => {
    for (const options of [{canonical: false}, {sectionMissing: true}, {sectionWrongTab: true}, {sectionWrongOwner: true}, {columns: 2}, {canonicalBusiness: true}]) {
        const env = harness(), page = env.form(options); await env.refresh(page);
        assert.equal(env.calls.length, 0, JSON.stringify(options));
        assert.match(page.wrapper.find(".ipsol-conversation-notice").text(), /migration.*cache/);
        assert.equal(page.details.label, "Details"); assert.equal(page.details.df.hidden, 0);
        if (page.fields.custom_wrongly_inserted_business_field) assert.equal(page.fields.custom_wrongly_inserted_business_field.df.hidden, 0);
        await env.refresh(page); assert.equal(page.wrapper.find(".ipsol-conversation-notice").length, 1);
    }
});

test("disabled app leaves legacy content intact and does not fetch or poll", async () => {
    for (const enabled of [false, 0, "0"]) {
        const env = harness({enabled}), page = env.form({legacy: true}); await env.refresh(page);
        assert.equal(page.legacyField.$wrapper.text(), "Existing legacy controller");
        assert.equal(page.legacyField.df.hidden, 0); assert.equal(page.oldTab.df.hidden, 0);
        assert.equal(page.canonicalTab.df.hidden, 1); assert.equal(page.details.df.hidden, 0);
        assert.equal(env.calls.length, 0); assert.equal(env.timers.size, 0);
        assert.match(page.wrapper.find(".ipsol-conversation-notice").text(), /ipsol_customer_conversation_app/);
    }
});

test("turning app off restores legacy visibility and disposes active listeners", async () => {
    const env = harness(), page = env.form({legacy: true}); await env.refresh(page);
    assert.equal(page.oldTab.df.hidden, 1);
    env.runtime.frappe.boot.ipsol_customer_conversation_app = 0; await env.refresh(page);
    assert.equal(page.oldTab.df.hidden, 0); assert.equal(page.legacyField.df.hidden, 0);
    assert.equal(page.fields.ipsol_conversation.$wrapper.find(".ipsol-conversations").length, 0);
    assert.equal(env.timers.size, 0); assert.equal(env.realtime.size, 0);
    assert.equal([...page.canonicalTab.tab_link[0].events.keys()].filter(key => key.includes("ipsolConversation")).length, 0);
});

test("a previously hidden legacy tab stays hidden when the app is turned off", async () => {
    const env = harness(), page = env.form({legacy: true, legacyHidden: true}); await env.refresh(page);
    env.runtime.frappe.boot.ipsol_customer_conversation_app = 0; await env.refresh(page);
    assert.equal(page.oldTab.df.hidden, 1);
});

test("ordinary users receive nontechnical missing-interface guidance", async () => {
    const env = harness({roles: ["Sales User"]}), page = env.form({canonical: false}); await env.refresh(page);
    const message = page.wrapper.find(".ipsol-conversation-notice").text();
    assert.match(message, /administrator/); assert.doesNotMatch(message, /ipsol_|migration/);
});

test("load failure stays inside the canonical panel and Retry recovers", async () => {
    const env = harness({response(options, count) {
        if (count === 1) return Promise.reject(new Error("Unavailable"));
        return Promise.resolve({message: env.emptyHeaders});
    }});
    const page = env.form({legacy: true}); await env.refresh(page);
    const error = page.fields.ipsol_conversation.$wrapper.find(".ipsol-conversation-error");
    assert.equal(error.is(":visible"), true); assert.match(error.text(), /could not be loaded/);
    assert.equal(env.calls.length, 1); await error.find("button").trigger("click");
    assert.equal(env.calls.length, 2); assert.equal(error.is(":visible"), false);
    assert.match(page.fields.ipsol_conversation.$wrapper.text(), /No emails in this section/);
});

test("repeat evaluation and refresh do not duplicate controller, polling or listeners", async () => {
    const env = harness(); env.evaluate();
    assert.equal(env.handlers.size, 11); assert.ok([...env.handlers.values()].every(rows => rows.length === 1));
    const page = env.form({legacy: true}); await env.refresh(page); await env.refresh(page);
    assert.equal(page.fields.ipsol_conversation.$wrapper.find(".ipsol-conversations").length, 1);
    assert.equal(env.timers.size, 1); assert.equal(env.realtime.size, 1);
    assert.equal([...page.canonicalTab.tab_link[0].events.keys()].filter(key => key.includes("ipsolConversation")).length, 2);
});

test("navigation disposes polling and tab handlers; next document gets its own scope", async () => {
    const env = harness(), first = env.form({legacy: true}); await env.refresh(first);
    env.routeHandlers.forEach(callback => callback({route: "List/Quotation"}));
    assert.equal(env.timers.size, 0); assert.equal(env.realtime.size, 0);
    assert.equal([...first.canonicalTab.tab_link[0].events.keys()].filter(key => key.includes("ipsolConversation")).length, 0);
    const second = env.form({legacy: true, doctype: "Quotation", name: "TEST-QUOTE-2"}); await env.refresh(second);
    assert.equal(env.calls.at(-1).args.name, "TEST-QUOTE-2"); assert.equal(env.timers.size, 1); assert.equal(env.realtime.size, 1);
});

test("new documents show the save requirement without fetching emails", async () => {
    const env = harness(), page = env.form({legacy: true, isNew: true}); await env.refresh(page);
    assert.equal(env.calls.length, 0); assert.equal(env.timers.size, 0);
    assert.match(page.fields.ipsol_conversation.$wrapper.text(), /Save this document/);
    assert.equal(page.details.df.hidden, 0);
});

test("RFQ supplier groups stay collapsed until opened and use the selected supplier scope", async () => {
    const env = harness({response(options) {
        if (options.method.endsWith("supplier_tiles")) return {message: [{supplier: "CG Valves", email: "quotes@cg.example", status: "Quotation Received", reply_count: 2, total: 3, counts: {unread: 1, today: 1}, quotations: [{name: "SQ-1", docstatus: 0}]}]};
        return {message: {...env.emptyHeaders, side: "supplier"}};
    }});
    const page = env.form({doctype: "Request for Quotation", legacy: true}); await env.refresh(page);
    assert.equal(page.oldTab.df.hidden, 1);
    const groups = page.wrapper.find("details.ipsol-thread"), group = groups.first();
    assert.equal(groups.length, 2); assert.equal(group[0].open, undefined);
    assert.match(group.text(), /CG Valves.*Quotation Received.*SQ-1.*Draft/);
    assert.equal(env.calls.length, 2);
    assert.ok(env.calls.some(call => call.method.endsWith(".unmatched_headers")));
    group.prop("open", true); await group.trigger("toggle"); await env.flush();
    const request = env.calls.find(call => call.method.endsWith(".headers"));
    assert.equal(request.args.supplier, "CG Valves"); assert.equal(request.args.name, "TEST-1");
    assert.match(group.text(), /No messages yet/);
});

test("unmatched RFQ emails use a separate review group and are not marked read or assigned on open", async () => {
    const env = harness({response(options) {
        if (options.method.endsWith(".supplier_tiles")) return {message: []};
        if (options.method.endsWith(".unmatched_headers")) return {message: {...env.emptyHeaders, total: 1, rows: [{name: "UNMATCHED-1", sender: "unknown@vendor.example", subject: "RFQ reply", recipients: "proc@ngt-fzco.ae", sent_or_received: "Received", custom_rfq_read: 0}]}};
        if (options.method.endsWith(".unmatched_messages")) return {message: {rows: []}};
        throw new Error("Unexpected mutation or lookup: " + options.method);
    }});
    const page = env.form({doctype: "Request for Quotation"}); await env.refresh(page);
    const group = page.wrapper.find("details.ipsol-thread").first();
    assert.match(group.text(), /Unmatched \/ Ambiguous Emails.*Needs review/);
    assert.equal(env.calls.length, 2);
    group.prop("open", true); await group.trigger("toggle"); await env.flush();
    assert.match(group.text(), /unknown@vendor.example/);
    assert.equal(env.calls.length, 3);
    assert.equal(env.calls.at(-1).method, "ipsol_rfq_manager.unified_conversations.unmatched_messages");
    assert.equal(env.calls.at(-1).args.communications, '["UNMATCHED-1"]');
    assert.ok(env.calls.every(call => !/set_read|reassign|email.make/.test(call.method)));
});

test("automatic refresh works with open customer sections and pauses for dirty documents", async () => {
    const env = harness(), page = env.form(); await env.refresh(page);
    assert.equal(page.wrapper.find("details.ipsol-thread").first()[0].open, true);
    assert.equal(env.calls.length, 1);
    await [...env.timers.values()][0](); await env.flush();
    assert.equal(env.calls.length, 2);
    page.frm.is_dirty = () => true;
    await [...env.timers.values()][0](); await env.flush();
    assert.equal(env.calls.length, 2);
});

test("reminders require explicit Send, skip fresh replies and keep suppliers separately addressed", async () => {
    const sender = "proc@ngt-fzco.ae", secondSender = "alternate@ngt-fzco.ae";
    const rows = ["A", "B", "C"].map(supplier => ({supplier, email: supplier.toLowerCase() + "@vendor.example", status: "Awaiting Reply", reply_count: 0, quotations: []}));
    const env = harness({response(options) {
        if (options.method.endsWith(".compose_context")) return {message: {senders: [sender, secondSender], signatures: {[sender]: "Signature A", [secondSender]: "Signature B"}}};
        if (options.method.endsWith(".supplier_tiles")) return {message: rows.map(row => row.supplier === "B" ? {...row, reply_count: 1} : row)};
        if (options.method.endsWith(".history")) return {message: {html: "History for " + options.args.supplier}};
        if (options.method.endsWith("email.make")) return {message: {name: "COMM-" + options.args.recipients}};
        if (options.method.endsWith(".set_link")) return {message: {}};
        throw new Error("Unexpected call: " + options.method);
    }});
    env.runtime.frappe.boot.email_accounts = [sender, secondSender].map(email_id => ({email_id, enable_outgoing: 1}));
    const page = env.form({doctype: "Request for Quotation"});
    const dialog = await env.runtime.window.ipsol_conversation_reminders(page.frm, rows);
    assert.equal(env.calls.length, 1); assert.ok(env.calls[0].method.endsWith(".compose_context"));
    await dialog.set_value("sender", secondSender); assert.equal(dialog.get_value("signature"), "Signature B");
    await dialog.set_value("signature", "Edited signature");
    await dialog.send();
    const sends = env.calls.filter(call => call.method.endsWith("email.make"));
    assert.deepEqual(sends.map(call => call.args.recipients), ["a@vendor.example", "c@vendor.example"]);
    assert.ok(sends.every(call => call.args.sender === secondSender && call.args.cc === undefined));
    assert.match(sends[0].args.content, /Edited signature.*History for A/);
    assert.doesNotMatch(sends[0].args.content, /History for C/);
    assert.match(sends[1].args.content, /Edited signature.*History for C/);
});

test("reminder Select all after partial failure never retries an already queued supplier", async () => {
    const sender = "proc@ngt-fzco.ae", attempts = new Map();
    const rows = ["A", "B"].map(supplier => ({supplier, email: supplier.toLowerCase() + "@vendor.example", status: "Awaiting Reply", reply_count: 0, quotations: []}));
    const env = harness({response(options) {
        if (options.method.endsWith(".compose_context")) return {message: {senders: [sender], signatures: {}}};
        if (options.method.endsWith(".supplier_tiles")) return {message: rows};
        if (options.method.endsWith("email.make")) {
            const recipient = options.args.recipients, count = (attempts.get(recipient) || 0) + 1;
            attempts.set(recipient, count);
            if (recipient === "b@vendor.example" && count === 1) throw new Error("Queue failed");
            return {message: {name: "COMM-" + recipient}};
        }
        if (options.method.endsWith(".set_link")) {
            if (options.args.supplier === "A") throw new Error("Link failed after queue success");
            return {message: {}};
        }
        throw new Error("Unexpected call: " + options.method);
    }});
    env.runtime.frappe.boot.email_accounts = [{email_id: sender, enable_outgoing: 1}];
    const page = env.form({doctype: "Request for Quotation"});
    const dialog = await env.runtime.window.ipsol_conversation_reminders(page.frm, rows);
    await dialog.set_value("include_history", 0); await dialog.send();
    assert.equal(attempts.get("a@vendor.example"), 1); assert.equal(attempts.get("b@vendor.example"), 1);
    const all = dialog.fields_dict.suppliers.$wrapper.find("input").first(); all.prop("checked", true); await all.trigger("change");
    await dialog.send();
    assert.equal(attempts.get("a@vendor.example"), 1); assert.equal(attempts.get("b@vendor.example"), 2);
});

test("customer pagination cannot append stale rows after manual refresh and deduplicates overlapping pages", async () => {
    const row = name => ({name, subject: name, section: "customer", sender: "client@example.com", recipients: "sales@ipsol-intl.com", sent_or_received: "Received", custom_customer_read: 1});
    let headerCount = 0, finishOldPage;
    const oldPage = new Promise(resolve => {finishOldPage = resolve;});
    const env = harness({response(options) {
        if (options.method.endsWith(".headers")) {
            headerCount++;
            if (headerCount === 1) return {message: {...env.emptyHeaders, rows: [row("FIRST")], has_more: true}};
            if (headerCount === 2) return oldPage;
            if (headerCount === 3) return {message: {...env.emptyHeaders, rows: [row("NEWEST"), row("FIRST")], has_more: true}};
            if (headerCount === 4) return {message: {...env.emptyHeaders, rows: [row("FIRST"), row("OLDER")], has_more: false}};
            throw new Error("Unexpected extra pagination request");
        }
        if (options.method.endsWith(".messages")) return {message: {rows: []}};
        throw new Error("Unexpected call: " + options.method);
    }});
    const page = env.form(); await env.refresh(page);
    const byLabel = label => env.$(page.wrapper.find("button").elements.find(element => element.text() === label));
    const more = byLabel("Load more emails");
    const pendingPagination = more.trigger("click"); await env.flush();
    assert.equal(headerCount, 2);
    await more.trigger("click"); assert.equal(headerCount, 2, "a second click cannot start overlapping pagination");
    await byLabel("Refresh").trigger("click"); await env.flush();
    assert.equal(headerCount, 3);
    const rendered = () => page.wrapper.find("article.ipsol-mail").elements.map(element => element.attributes["data-comm"]);
    assert.deepEqual(rendered(), ["NEWEST", "FIRST"]);
    finishOldPage({message: {...env.emptyHeaders, rows: [row("STALE"), row("FIRST")], has_more: true}});
    await pendingPagination; await env.flush();
    assert.deepEqual(rendered(), ["NEWEST", "FIRST"], "a stale pre-refresh page must be ignored");
    await more.trigger("click"); await env.flush();
    assert.deepEqual(rendered(), ["NEWEST", "FIRST", "OLDER"], "an overlapping row appears only once");
    const headers = env.calls.filter(call => call.method.endsWith(".headers"));
    assert.deepEqual(headers.map(call => call.args.start), [0, 1, 0, 2]);
});

test("group Reply and Reply All on an extracted customer inquiry use the real source Communication", async () => {
    const source = {name: "INTERNAL-FORWARD-1", subject: "Forwarded customer RFQ", section: "internal", sender: "sales@ipsol-intl.com", recipients: "crm@ipsol-intl.com", sent_or_received: "Received", custom_customer_read: 1};
    const env = harness({response(options) {
        if (options.method.endsWith(".headers")) return {message: {...env.emptyHeaders, rows: [source], sections: {customer: 0, internal: 1, other: 0}}};
        if (options.method.endsWith(".messages")) return {message: {rows: [{...source, content: "Internal introduction", files: [], extracted_customer: {name: "NOT-A-REAL-COMMUNICATION", subject: "Customer RFQ", sender: "buyer@example.com", recipients: "sales@ipsol-intl.com", content: "Please quote these valves."}}]}};
        if (options.method.endsWith(".compose_context")) return {message: {recipients: "buyer@example.com", subject: "Re: Customer RFQ"}};
        throw new Error("Unexpected mutation: " + options.method);
    }});
    // Body sanitization has separate real-DOM checks. Here the boundary is
    // plain text so this test can exercise actual grouping and reply binding.
    env.runtime.window.ipsol_conversation_ui.splitBody = value => ({fullHTML: String(value), latestHTML: String(value), hasQuoted: false});
    const composers = [];
    env.runtime.window.ipsol_conversation_composer = async (frm, values, mode) => composers.push({values, mode});
    const page = env.form(); await env.refresh(page);
    const group = page.wrapper.find('[data-conversation="customer"]');
    assert.equal(group.find("article.ipsol-mail").length, 1);
    assert.match(group.text(), /1 extracted inquiry/);
    assert.equal(group.find("article.ipsol-mail").attr("data-comm"), "INTERNAL-FORWARD-1");
    const actions = group.find(".ipsol-thread-tools").find("button");
    for (const label of ["Reply", "Reply All"]) await env.$(actions.elements.find(element => element.text() === label)).trigger("click");
    const requests = env.calls.filter(call => call.method.endsWith(".compose_context"));
    assert.deepEqual(requests.map(call => call.args.mode), ["reply", "all"]);
    assert.ok(requests.every(call => call.args.communication === "INTERNAL-FORWARD-1"));
    assert.deepEqual(composers.map(value => value.mode), ["reply", "all"]);
    assert.ok(env.calls.every(call => !call.method.endsWith("email.make")));
});

test("supplier unread badge updates immediately after successful read confirmation", async () => {
    let confirmRead;
    const confirmation = new Promise(resolve => {confirmRead = resolve;});
    const messages = ["SUPPLIER-MAIL-1", "SUPPLIER-MAIL-2"].map(name => ({name, subject: "Vendor offer", sender: "quotes@vendor.example", recipients: "proc@ngt-fzco.ae", sent_or_received: "Received", custom_rfq_read: 0}));
    const env = harness({response(options) {
        if (options.method.endsWith(".supplier_tiles")) return {message: [{supplier: "CG Valves", email: "quotes@vendor.example", status: "Quotation Received", reply_count: 2, total: 2, counts: {unread: 2, today: 2}, quotations: []}]};
        if (options.method.endsWith(".unmatched_headers")) return {message: {...env.emptyHeaders, total: 0}};
        if (options.method.endsWith(".headers")) return {message: {...env.emptyHeaders, rows: messages, side: "supplier", counts: {unread: 2, today: 2}}};
        if (options.method.endsWith(".messages")) return {message: {rows: []}};
        if (options.method.endsWith(".set_read_many")) return confirmation;
        throw new Error("Unexpected call: " + options.method);
    }});
    const page = env.form({doctype: "Request for Quotation"}); await env.refresh(page);
    const group = page.wrapper.find("details.ipsol-thread").first();
    assert.equal(group.find(".ipsol-supplier-unread").text(), "2 new");
    group.prop("open", true); await group.trigger("toggle"); await env.flush();
    const request = env.calls.find(call => call.method.endsWith(".set_read_many"));
    assert.ok(request); assert.equal(request.args.supplier, "CG Valves");
    assert.equal(group.find(".ipsol-supplier-unread").text(), "2 new", "retain unread badge until server success");
    confirmRead({message: {updated: 2}}); await env.flush(); await env.flush();
    assert.equal(group.find(".ipsol-supplier-unread").length, 0);
    assert.equal(group.find(".ipsol-unread").length, 0);
    assert.match(page.wrapper.find(".ipsol-conversation-heading").text(), /0 unread/);
    assert.equal(env.calls.filter(call => call.method.endsWith(".supplier_tiles")).length, 1, "badge updates without a second supplier list fetch");
});

test("every conversation sends preserved email HTML only to the isolated renderer", async () => {
    const doctypes = ["Lead", "Opportunity", "Quotation", "Sales Order", "Delivery Note", "Sales Invoice", "Request for Quotation", "Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice"];
    const display = "<html><head><style>.brand{color:navy}</style></head><body><p class='brand'>Original design</p></body></html>";
    for (const doctype of doctypes) {
        const row = {name: "STYLED-EMAIL", subject: "Branded quotation", section: "customer", sender: "partner@example.com", recipients: "sales@ipsol-intl.com", sent_or_received: "Received", custom_customer_read: 1, custom_rfq_read: 1};
        const env = harness({response(options) {
            if (options.method.endsWith(".supplier_tiles")) return {message: [{supplier: "Vendor", email: row.sender, status: "Quotation Received", reply_count: 1, total: 1, counts: {unread: 0, today: 0}, quotations: []}]};
            if (options.method.endsWith(".unmatched_headers")) return {message: {...env.emptyHeaders, total: 0}};
            if (options.method.endsWith(".headers")) return {message: {...env.emptyHeaders, rows: [row]}};
            if (options.method.endsWith(".messages")) return {message: {rows: [{...row, content: "Sanitized outgoing-safe version", display_html: display, files: []}]}};
            throw new Error("Unexpected call: " + options.method);
        }});
        const page = env.form({doctype}); page.frm.doc.supplier = "Vendor";
        await env.refresh(page);
        if (doctype === "Request for Quotation") {
            const group = page.wrapper.find('[data-conversation="Vendor"]');
            group.prop("open", true); await group.trigger("toggle"); await env.flush();
        }
        assert.equal(env.renderedEmails.length, 1, doctype);
        assert.equal(env.renderedEmails[0].raw, display, doctype);
        assert.equal(env.renderedEmails[0].options.externalImages, true, doctype);
        assert.equal(page.wrapper.find(".ipsol-mail-body").text(), "Formatted email frame", "Raw email HTML must never be inserted into the form DOM");
    }
});

test("a missing email renderer produces the existing asset-update notice", async () => {
    const env = harness(), page = env.form();
    delete env.runtime.window.ipsol_email_renderer;
    await env.refresh(page);
    assert.equal(env.calls.length, 0);
    assert.match(page.wrapper.text(), /Complete the app migration, clear the site cache and reload ERPNext/);
    assert.equal(page.details.label, "Details");
});

test("external images appearing only in quoted history still have a hide control", async () => {
    const row = {name: "QUOTED-PICTURE", subject: "Re: Offer", sender: "vendor@example.com", recipients: "proc@ngt-fzco.ae", sent_or_received: "Received", custom_rfq_read: 1};
    const env = harness({response(options) {
        if (options.method.endsWith(".headers")) return {message: {...env.emptyHeaders, rows: [row], side: "supplier"}};
        if (options.method.endsWith(".messages")) return {message: {rows: [{...row, content: "New reply", display_html: '<p>New reply</p><blockquote><img src="https://vendor.example/logo.png"></blockquote>', files: []}]}};
        throw new Error("Unexpected call: " + options.method);
    }});
    env.runtime.window.ipsol_email_renderer.render = (container, raw, options) => {
        env.renderedEmails.push({raw, options});
        return {hasQuoted: true, hasExternalImages: options.full};
    };
    const page = env.form({doctype: "Supplier Quotation"}); page.frm.doc.supplier = "Vendor";
    await env.refresh(page);
    const byLabel = label => env.$(page.wrapper.find("button").elements.find(element => element.text() === label));
    assert.equal(env.renderedEmails[0].options.full, false);
    assert.equal(byLabel("Hide external email images").is(":visible"), false);
    await byLabel("Show Full Thread").trigger("click");
    assert.equal(byLabel("Hide external email images").is(":visible"), true);
    await byLabel("Hide external email images").trigger("click");
    assert.equal(env.renderedEmails.at(-1).options.externalImages, false);
    assert.equal(byLabel("Show external email images").is(":visible"), true);
});
