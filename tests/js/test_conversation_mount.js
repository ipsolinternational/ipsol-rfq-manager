"use strict";

// Execute the shipped controller against small DOM/Frappe boundaries. These
// tests check migration and lifecycle behavior; they are not a browser test.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../ipsol_rfq_manager/public/js/unified_conversations.js"), "utf8");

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
    }
    contains(other) { return this === other || this.children.some(child => child.contains(other)); }
    visible() { return !this.hidden && (!this.parent || this.parent.visible()); }
    text() { return this.textValue + this.children.map(child => child.text()).join(""); }
}

function harness({enabled = true, roles = ["System Manager"], response} = {}) {
    const root = new Element("main");
    function matches(element, selector) {
        if (selector.endsWith(":visible")) return element.visible() && matches(element, selector.slice(0, -8));
        if (selector === "details[open]") return element.tag === "details" && element.open;
        if (selector.startsWith(".")) return selector.slice(1).split(".").every(name => element.classes.has(name));
        return element.tag === selector;
    }
    function descendants(element) { return element.children.flatMap(child => [child, ...descendants(child)]); }
    function detach(element) {
        if (element.parent) element.parent.children = element.parent.children.filter(child => child !== element);
        element.parent = null;
    }
    class Query {
        constructor(elements) { this.elements = elements; this.length = elements.length; elements.forEach((el, i) => { this[i] = el; }); }
        appendTo(target) { $(target).append(this); return this; }
        prependTo(target) {
            const parent = $(target)[0];
            this.elements.forEach(element => { detach(element); element.parent = parent; parent.children.unshift(element); });
            return this;
        }
        append(value) {
            const children = value instanceof Query ? value.elements : [value];
            this.elements.forEach(parent => children.forEach(child => { detach(child); child.parent = parent; parent.children.push(child); }));
            return this;
        }
        empty() { this.elements.forEach(element => { element.children.forEach(child => { child.parent = null; }); element.children = []; element.textValue = ""; }); return this; }
        remove() { this.elements.forEach(detach); return this; }
        find(selector) { return new Query(this.elements.flatMap(descendants).filter(element => matches(element, selector))); }
        text(value) {
            if (value === undefined) return this.elements.map(element => element.text()).join("");
            this.empty(); this.elements.forEach(element => { element.textValue = String(value); }); return this;
        }
        addClass(value) { this.elements.forEach(element => value.split(/\s+/).filter(Boolean).forEach(name => element.classes.add(name))); return this; }
        removeClass(value) { this.elements.forEach(element => value.split(/\s+/).forEach(name => element.classes.delete(name))); return this; }
        attr(name, value) { this.elements.forEach(element => { element.attributes[name] = value; }); return this; }
        css() { return this; }
        hide() { return this.toggle(false); }
        show() { return this.toggle(true); }
        toggle(show) { this.elements.forEach(element => { element.hidden = !show; }); return this; }
        is(selector) { return this.elements.some(element => selector === ":visible" ? element.visible() : matches(element, selector)); }
        on(name, handler) { this.elements.forEach(element => element.events.set(name, handler)); return this; }
        one(name, handler) { return this.on(name, handler); }
        async trigger(name) { for (const element of this.elements) await element.events.get(name)?.call(element, {preventDefault() {}}); }
    }
    function $(value) {
        if (value instanceof Query) return value;
        if (value instanceof Element) return new Query([value]);
        if (typeof value === "string" && value.startsWith("<")) {
            const tag = value.match(/^<(\w+)/)[1];
            const attributes = {};
            for (const match of value.matchAll(/([\w-]+)=['"]([^'"]*)['"]/g)) attributes[match[1]] = match[2];
            return new Query([new Element(tag, attributes)]);
        }
        if (typeof value === "string") return new Query(descendants(root).filter(element => matches(element, value)));
        return new Query([]);
    }
    const handlers = new Map(), timers = new Map(), realtime = new Set(), routeHandlers = [], calls = [];
    let nextTimer = 0;
    const emptyHeaders = {rows: [], counts: {unread: 0, today: 0}, has_more: false, side: "customer", can_write: true};
    const runtime = {
        window: {location: {hash: "#custom_customer_conversation"}},
        document: {hidden: false, createTextNode(text) {const node = new Element("#text"); node.textValue = text; return node;}},
        $, console,
        __(text, values) { return (values || []).reduce((value, replacement, index) => value.replace(`{${index}}`, replacement), text); },
        setInterval(callback) { const id = ++nextTimer; timers.set(id, callback); return id; },
        clearInterval(id) { timers.delete(id); },
        frappe: {
            boot: {ipsol_customer_conversation_app: enabled}, user_roles: roles,
            router: {on(event, callback) { routeHandlers.push(callback); }},
            realtime: {on(event, callback) { realtime.add(callback); }, off(event, callback) { realtime.delete(callback); }},
            ui: {form: {on(doctype, events) {const rows = handlers.get(doctype) || []; rows.push(events); handlers.set(doctype, rows);}}},
            utils: {get_form_link(doctype, name) {return `/app/${doctype}/${name}`;}},
            async call(options) {
                calls.push(options);
                if (response) return response(options, calls.length);
                return {message: options.method.endsWith("supplier_tiles") ? [] : emptyHeaders};
            },
        },
    };
    vm.createContext(runtime);
    const evaluate = () => vm.runInContext(source, runtime, {filename: "unified_conversations.js"});
    evaluate();
    function form({legacy = false, canonical = true, legacyType = "HTML", legacyTabType = "Tab Break", legacyWrongTab = false, doctype = "Opportunity", name = "TEST-1", isNew = false} = {}) {
        const wrapper = $("<div class='form-layout'>").appendTo(root);
        const tabs = [];
        const fields = {};
        const toggles = [];
        function tab(fieldname, label, fieldtype = "Tab Break") {
            const tabLink = $("<li>").appendTo(wrapper);
            $("<button class='nav-link'>").text(label).appendTo(tabLink);
            const value = {df: {fieldname, fieldtype, label}, label, tab_link: tabLink, wrapper: $("<div class='tab-pane'>").appendTo(wrapper)};
            tabs.push(value); return value;
        }
        function field(fieldname, fieldtype, parentTab) {
            return fields[fieldname] = {df: {fieldname, fieldtype, hidden: 0}, tab: parentTab, $wrapper: $("<div>").appendTo(parentTab.wrapper)};
        }
        const details = tab("__details", "Details");
        const other = field("custom_business_notes", "HTML", details);
        other.$wrapper.text("Preserve business notes");
        let oldTab;
        if (legacy) {
            oldTab = tab("custom_customer_conversation", "Customer Conversation", legacyTabType);
            field("custom_customer_email_threads", legacyType, legacyWrongTab ? details : oldTab);
        }
        if (canonical) {
            const current = tab("ipsol_conversation_tab", "Customer Conversation");
            field("ipsol_conversation", "HTML", current);
            field("custom_customer_rfq_number", "Data", current).$wrapper.text("CUSTOMER-REFERENCE");
        }
        const frm = {
            doctype, doc: {name, docstatus: 0}, fields_dict: fields, layout: {tabs, wrapper},
            is_new() {return isNew;}, is_dirty() {return false;},
            toggle_display(fieldname, show) {
                toggles.push([fieldname, show]);
                const value = fields[fieldname] || tabs.find(value => value.df.fieldname === fieldname);
                if (value) {value.df.hidden = show ? 0 : 1; (value.$wrapper || value.wrapper).toggle(show);}
            },
        };
        runtime.window.cur_frm = frm;
        return {frm, fields, tabs, wrapper, toggles, oldTab};
    }
    const refresh = async value => {
        runtime.window.cur_frm = value.frm;
        for (const handler of handlers.get(value.frm.doctype)) handler.refresh(value.frm);
        await new Promise(resolve => setImmediate(resolve));
    };
    return {runtime, $, root, handlers, timers, realtime, routeHandlers, calls, evaluate, form, refresh, emptyHeaders};
}

test("existing customer tab hosts the full app; reference controls and bookmark survive", async () => {
    const env = harness();
    const page = env.form({legacy: true});
    await env.refresh(page);
    assert.equal(page.fields.custom_customer_email_threads.$wrapper.find(".ipsol-conversations").length, 1);
    assert.equal(page.fields.ipsol_conversation.$wrapper.find(".ipsol-conversations").length, 0);
    assert.equal(page.fields.ipsol_conversation.df.hidden, 1);
    const tab = page.tabs.find(tab => tab.df.fieldname === "ipsol_conversation_tab");
    assert.equal(tab.label, "Conversation Settings");
    assert.equal(tab.tab_link.find(".nav-link").text(), "Conversation Settings");
    assert.equal(page.fields.custom_customer_rfq_number.df.hidden, 0);
    assert.equal(page.fields.custom_customer_rfq_number.$wrapper.text(), "CUSTOMER-REFERENCE");
    assert.equal(page.fields.custom_business_notes.$wrapper.text(), "Preserve business notes");
    assert.equal(env.runtime.window.location.hash, "#custom_customer_conversation");
    assert.equal(env.calls[0].method, "ipsol_rfq_manager.unified_conversations.headers");
    assert.equal(env.calls[0].args.name, "TEST-1");
    assert.match(page.fields.custom_customer_email_threads.$wrapper.text(), /Compose.*Refresh.*Find by RFQ reference/);
});

test("fresh forms use the canonical host without changing its tab label", async () => {
    const env = harness();
    const page = env.form();
    await env.refresh(page);
    assert.equal(page.fields.ipsol_conversation.$wrapper.find(".ipsol-conversations").length, 1);
    assert.equal(page.tabs.find(tab => tab.df.fieldname === "ipsol_conversation_tab").label, "Customer Conversation");
});

test("similar fields of the wrong type or in another tab are never adopted", async () => {
    for (const options of [{legacyType: "Data"}, {legacyTabType: "Section Break"}, {legacyWrongTab: true}]) {
        const env = harness();
        const page = env.form({legacy: true, ...options});
        page.fields.custom_customer_email_threads.$wrapper.text("Existing customization");
        await env.refresh(page);
        assert.equal(page.fields.custom_customer_email_threads.$wrapper.text(), "Existing customization");
        assert.equal(page.fields.ipsol_conversation.$wrapper.find(".ipsol-conversations").length, 1);
    }
});

test("disabled app leaves legacy HTML intact and explains activation to an administrator", async () => {
    for (const enabled of [false, 0, "0"]) {
        const env = harness({enabled});
        const page = env.form({legacy: true});
        page.fields.custom_customer_email_threads.$wrapper.text("Existing legacy controller");
        await env.refresh(page);
        assert.equal(page.fields.custom_customer_email_threads.$wrapper.text(), "Existing legacy controller");
        assert.equal(env.calls.length, 0);
        assert.equal(env.timers.size, 0);
        assert.match(page.wrapper.find(".ipsol-conversation-notice").text(), /ipsol_customer_conversation_app/);
        assert.equal(page.fields.ipsol_conversation.df.hidden, 1);
    }
});

test("missing fields produce actionable guidance instead of a silent empty screen", async () => {
    const env = harness();
    const page = env.form({canonical: false});
    await env.refresh(page);
    assert.equal(env.calls.length, 0);
    assert.match(page.wrapper.find(".ipsol-conversation-notice").text(), /migration.*cache/);
    await env.refresh(page);
    assert.equal(page.wrapper.find(".ipsol-conversation-notice").length, 1);
});

test("ordinary users receive nontechnical missing-interface guidance", async () => {
    const env = harness({roles: ["Sales User"]});
    const page = env.form({canonical: false});
    await env.refresh(page);
    const message = page.wrapper.find(".ipsol-conversation-notice").text();
    assert.match(message, /administrator/);
    assert.doesNotMatch(message, /ipsol_|migration/);
});

test("initial load error stays in the panel and Retry loads the conversation", async () => {
    const env = harness({response(options, count) {
        if (count === 1) return Promise.reject(new Error("Unavailable"));
        return Promise.resolve({message: env.emptyHeaders});
    }});
    const page = env.form({legacy: true});
    await env.refresh(page);
    const error = page.wrapper.find(".ipsol-conversation-error");
    assert.equal(error.is(":visible"), true);
    assert.match(error.text(), /could not be loaded/);
    assert.equal(env.calls.length, 1);
    await error.find("button").trigger("click");
    assert.equal(env.calls.length, 2);
    assert.equal(error.is(":visible"), false);
    assert.match(page.fields.custom_customer_email_threads.$wrapper.text(), /No linked emails/);
});

test("repeat script evaluation and form refresh do not duplicate controllers or polling", async () => {
    const env = harness();
    env.evaluate();
    assert.equal(env.handlers.size, 11);
    assert.ok([...env.handlers.values()].every(handlers => handlers.length === 1));
    const page = env.form({legacy: true});
    await env.refresh(page);
    await env.refresh(page);
    assert.equal(page.fields.custom_customer_email_threads.$wrapper.find(".ipsol-conversations").length, 1);
    assert.equal(env.timers.size, 1);
    assert.equal(env.realtime.size, 1);
});

test("navigation disposes polling and the next document mounts with its own scope", async () => {
    const env = harness();
    const first = env.form({legacy: true});
    await env.refresh(first);
    env.routeHandlers.forEach(callback => callback({route: "List/Quotation"}));
    assert.equal(env.timers.size, 0);
    assert.equal(env.realtime.size, 0);
    const second = env.form({legacy: true, doctype: "Quotation", name: "TEST-QUOTE-2"});
    await env.refresh(second);
    assert.equal(env.calls.at(-1).args.name, "TEST-QUOTE-2");
    assert.equal(env.timers.size, 1);
    assert.equal(env.realtime.size, 1);
});

test("new documents explain save requirement and never fetch a nonexistent conversation", async () => {
    const env = harness();
    const page = env.form({legacy: true, isNew: true});
    await env.refresh(page);
    assert.equal(env.calls.length, 0);
    assert.match(page.fields.custom_customer_email_threads.$wrapper.text(), /Save this document/);
});
