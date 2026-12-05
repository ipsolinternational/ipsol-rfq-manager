/* Original IPSOL supplier/customer presentation, in dedicated full-width tabs. */
(() => {
    if (window.ipsolUnifiedConversationsLoaded) return;
    window.ipsolUnifiedConversationsLoaded = true;
    const customer = ["Lead", "Opportunity", "Quotation", "Sales Order", "Delivery Note", "Sales Invoice"];
    const supplier = ["Request for Quotation", "Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice"];
    const api = "ipsol_rfq_manager.unified_conversations.";
    const call = async (method, args) => (await frappe.call({method: api + method, args})).message;
    const ui = window.ipsol_conversation_ui;
    const button = (parent, label, action, primary = false) => $("<button type='button' class='btn btn-sm'>")
        .addClass(primary ? "btn-primary" : "btn-default").text(__(label)).on("click", async function (event) {
            event.preventDefault(); event.stopPropagation();
            if (this.disabled) return;
            this.disabled = true;
            try {await action();} finally {this.disabled = false;}
        }).appendTo(parent);
    const badge = (parent, text, color = "") => $("<span class='ipsol-badge'>").addClass(color).text(text).appendTo(parent);
    let active = null;
    function dispose(removePanel = false) {
        if (!active) return;
        window.ipsol_email_renderer?.disposeAll(active.panel[0]);
        clearInterval(active.timer);
        frappe.realtime.off("ipsol_conversation_changed", active.realtime);
        active.tab?.tab_link?.off(".ipsolConversation");
        active.destroyed = true;
        if (removePanel) active.panel.remove();
        active = null;
    }
    frappe.router.on("change", () => dispose());
    const adminUser = () => (frappe.user_roles || []).includes("System Manager");
    function notice(frm, message) {
        frm.__ipsol_conversation_notice?.remove(); frm.__ipsol_conversation_notice = null;
        const parent = frm.layout?.wrapper || frm.page?.main;
        if (message && parent) frm.__ipsol_conversation_notice = $("<div class='alert alert-warning ipsol-conversation-notice' role='status'>").text(message).prependTo(parent);
    }
    function tabFor(frm, name) {return (frm.layout?.tabs || []).find(tab => tab.df?.fieldname === name && tab.df.fieldtype === "Tab Break");}
    function tabFields(frm, tab) {return Object.values(frm.fields_dict || {}).filter(field => field.tab === tab && !["Tab Break", "Section Break", "Column Break"].includes(field.df?.fieldtype));}
    function dedicatedHost(frm) {
        const tab = tabFor(frm, "ipsol_conversation_tab"), field = frm.fields_dict.ipsol_conversation, section = frm.fields_dict.ipsol_conversation_section;
        if (!tab || field?.df?.fieldtype !== "HTML" || field.tab !== tab || section?.df?.fieldtype !== "Section Break") return null;
        if (field.section !== section || section.columns?.length !== 1) return null;
        if (!tab.wrapper?.[0]?.contains(section.wrapper?.[0]) || !section.wrapper?.[0]?.contains(field.$wrapper?.[0])) return null;
        if (tabFields(frm, tab).some(item => item !== field && !item.df.hidden)) return null;
        return {field, tab};
    }
    function legacyVisibility(frm, enabled) {
        const names = customer.includes(frm.doctype) ? ["custom_customer_conversation"] : ["custom_supplier_conversation", "custom_supplier_conversations"];
        const htmlName = customer.includes(frm.doctype) ? "custom_customer_email_threads" : "custom_supplier_email_threads";
        const field = frm.fields_dict[htmlName];
        if (field?.df?.fieldtype !== "HTML") return;
        const tab = names.map(name => tabFor(frm, name)).find(value => value && field.tab === value);
        if (!tab) return;
        frm.__ipsol_legacy_visibility = frm.__ipsol_legacy_visibility || {};
        const remember = value => {if (!(value.df.fieldname in frm.__ipsol_legacy_visibility)) frm.__ipsol_legacy_visibility[value.df.fieldname] = !value.df.hidden;};
        remember(field);
        frm.toggle_display(htmlName, enabled ? false : frm.__ipsol_legacy_visibility[htmlName]);
        if (!tabFields(frm, tab).some(value => value !== field)) {
            remember(tab); frm.toggle_display(tab.df.fieldname, enabled ? false : frm.__ipsol_legacy_visibility[tab.df.fieldname]);
            if (enabled && window.location?.hash === "#" + tab.df.fieldname) tabFor(frm, "ipsol_conversation_tab")?.tab_link?.find(".nav-link").trigger("click");
        }
    }
    for (const dt of [...customer, ...supplier]) frappe.ui.form.on(dt, {refresh(frm) {
        const enabled = [true, 1, "1"].includes(frappe.boot.ipsol_customer_conversation_app), host = dedicatedHost(frm);
        notice(frm);
        if (!enabled) {
            if (active?.frm === frm) dispose(true);
            if (host) frm.toggle_display("ipsol_conversation_tab", false);
            legacyVisibility(frm, false);
            if (adminUser()) notice(frm, __("The app conversation interface is disabled. Set ipsol_customer_conversation_app to 1 in site configuration, clear the site cache, and reload ERPNext."));
            return;
        }
        if (!host || !ui || !window.ipsol_conversation_composer || !window.ipsol_email_renderer) {
            if (active?.frm === frm) dispose(true);
            notice(frm, adminUser() ? __("The dedicated conversation tab is not ready. Complete the app migration, clear the site cache and reload ERPNext. Your Details fields are preserved.") : __("The conversation interface is unavailable. Ask your administrator to complete the app update."));
            return;
        }
        frm.toggle_display("ipsol_conversation_tab", true); frm.toggle_display("ipsol_conversation", true); legacyVisibility(frm, true);
        if (frm.is_new()) {
            if (active?.frm === frm) dispose(true);
            host.field.$wrapper.empty().append($("<p class='text-muted'>").text(__("Save this document to load its conversation."))); return;
        }
        if (active?.frm === frm && active.name === frm.doc.name && host.field.$wrapper[0].contains(active.panel[0])) {active.refresh(false); return;}
        dispose(); mount(frm, host.field.$wrapper, host.tab);
    }});
    window.ipsol_conversations = window.ipsol_conversations || {};
    window.ipsol_conversations.compose = async function (frm, options = {}) {
        const dt = options.doctype || frm.doctype, name = options.name || frm.doc.name;
        if (frm.is_dirty()) return frappe.msgprint(__("Save the document before composing."));
        if (dt !== frm.doctype || name !== frm.doc.name) {
            await frappe.set_route("Form", dt, name); frm = window.cur_frm;
            if (!frm || frm.doctype !== dt || frm.doc.name !== name) return frappe.msgprint(__("Open the selected document before composing."));
        }
        const values = await call("compose_context", {doctype: dt, name, supplier: options.supplier || frm.doc.supplier, mode: "new"});
        if (frm.doctype !== dt || frm.doc.name !== name || frm.is_dirty()) return frappe.msgprint(__("The document changed while preparing this email. Open and save the original document first."));
        for (const field of ["subject", "message", "recipients"]) if (options[field] !== undefined) values[field] = options[field];
        return window.ipsol_conversation_composer(frm, values, "new", options);
    };
    function mount(frm, host, tab) {
        host.empty();
        const panel = $("<section class='ipsol-conversations'>").appendTo(host);
        const isRFQ = frm.doctype === "Request for Quotation", isCustomer = customer.includes(frm.doctype);
        const unmatchedKey = "__ipsol_unmatched_emails__";
        const state = {frm, name: frm.doc.name, panel, tab, destroyed: false, busy: false, groups: new Map(), rows: new Map(), details: new Map(), detailRequests: new Map(), displayPrefs: new Map(), excluded: false, counts: {}, tiles: [], customerOffset: 0, customerLoading: false, customerGeneration: 0};
        active = state;
        const args = (supplierName, extra = {}) => ({doctype: frm.doctype, name: state.name, supplier: supplierName || frm.doc.supplier || undefined, ...extra});
        const visible = () => !state.destroyed && window.cur_frm === frm && frm.doc.name === state.name && panel.is(":visible") && !document.hidden;
        const canRefresh = () => visible() && !frm.is_dirty() && !state.busy && !state.customerLoading && !$(".modal:visible").length && state.customerOffset <= 20
            && ![...state.groups.values()].some(group => group.busy || group.hydrating || group.offset > 20)
            && !window.getSelection?.().toString() && !window.ipsol_email_renderer.hasSelection(panel[0])
            && !panel.find("input:focus,textarea:focus,select:focus,[contenteditable]:focus").length;
        const heading = $("<div class='ipsol-conversation-heading'>").appendTo(panel), headingText = $("<div>").appendTo(heading);
        $("<h4>").text(__(isRFQ ? "Supplier Conversations" : isCustomer ? "Customer Conversation" : "Supplier Conversation")).appendTo(headingText);
        const summary = $("<div class='ipsol-muted'>").text(__("Newest to oldest · Refreshes every 30 seconds while this tab is open")).appendTo(headingText);
        const topActions = $("<div class='ipsol-actions'>").appendTo(heading);
        if (isRFQ) button(topActions, "Remind suppliers with 0 replies", () => window.ipsol_conversation_reminders(frm, state.tiles, () => refresh(true)));
        if (!isRFQ) button(topActions, "Compose Email", () => compose("new", null, frm.doc.supplier), true);
        if (frm.doctype === "Quotation") button(topActions, "Send Quotation by Email", emailQuotation, true);
        button(topActions, "Search more…", () => findCandidates());
        button(topActions, isRFQ ? "Refresh Messages" : "Refresh", () => refresh(true));
        const newMail = $("<div class='ipsol-new-mail' role='status'>").appendTo(panel).hide();
        const errorArea = $("<div class='alert alert-warning ipsol-conversation-error' role='alert'>").appendTo(panel).hide();
        const contextBar = $("<div class='ipsol-toolbar'>").appendTo(panel), contextText = $("<span class='ipsol-muted'>").appendTo(contextBar), contextActions = $("<div class='ipsol-actions'>").appendTo(contextBar);
        button(contextActions, "Link email", () => linkEmail());
        if (!isRFQ) button(contextActions, "Forward conversation", () => compose("conversation", null, frm.doc.supplier));
        if (frm.doctype === "Supplier Quotation" && frm.doc.docstatus === 0) button(contextActions, "Sync offer attachments", syncOfferAttachments);
        const excludedLabel = $("<label class='ipsol-muted'>").appendTo(contextActions);
        $("<input type='checkbox'>").on("change", function () {state.excluded = this.checked; refresh(true);}).appendTo(excludedLabel);
        excludedLabel.append(document.createTextNode(" " + __("Show excluded emails")));
        let search, statusFilter, unreadOnly;
        if (isRFQ) {
            const filters = $("<div class='ipsol-filters'>").appendTo(panel);
            search = $("<input type='search' class='form-control input-sm' aria-label='Search suppliers'>").attr("placeholder", __("Search supplier name or email…")).on("input", filterSuppliers).appendTo(filters);
            statusFilter = $("<select class='form-control input-sm' aria-label='Supplier response filter'>").appendTo(filters);
            for (const value of ["All responses", "Quotation Received", "Awaiting Reply", "Will Quote", "Technical Clarification", "No Quote", "No Stock"]) $("<option>").val(value).text(__(value)).appendTo(statusFilter);
            statusFilter.on("change", filterSuppliers);
            const unreadLabel = $("<label class='ipsol-muted'>").appendTo(filters);
            unreadOnly = $("<input type='checkbox'>").on("change", filterSuppliers).appendTo(unreadLabel); unreadLabel.append(document.createTextNode(" " + __("Unread only")));
            button(filters, "Collapse all", () => panel.find("details.ipsol-thread").prop("open", false));
        }
        const threads = $("<div class='ipsol-threads'>").appendTo(panel), more = button(panel, "Load more emails", () => loadCustomer(false).catch(error => showError(error))); more.hide();
        function setSummary(counts) {
            state.counts = counts || {};
            summary.text(__("{0} unread · {1} received today · Newest to oldest · Refreshes every 30 seconds", [counts.unread || 0, counts.today || 0]));
            newMail.toggle((counts.unread || 0) > 0).text(__("{0} new incoming email(s) — open a conversation to read the messages.", [counts.unread || 0]));
        }
        function showError(error, retry = () => refresh(true)) {
            if (state.destroyed) return;
            errorArea.empty().show(); $("<p>").text(__("The conversation could not be loaded. Your existing emails are unchanged.")).appendTo(errorArea); button(errorArea, "Retry", retry);
        }
        function thread(key, title, options = {}) {
            const element = $("<details class='ipsol-thread'>").attr("data-conversation", key).appendTo(threads);
            if (options.section) element.addClass("ipsol-section");
            const titleRow = $("<summary>").appendTo(element), titleBody = $("<div class='ipsol-thread-title'>").appendTo(titleRow);
            $("<strong>").text(title).appendTo(titleBody);
            const description = $("<div class='ipsol-muted'>").appendTo(titleBody), counts = $("<div class='ipsol-thread-counts'>").appendTo(titleBody), status = $("<div class='ipsol-thread-status'>").appendTo(titleRow);
            const body = $("<div class='ipsol-thread-body'>").appendTo(element), tools = $("<div class='ipsol-thread-tools'>").appendTo(body);
            const actions = $("<div class='ipsol-actions'>").appendTo(tools), extra = $("<div class='ipsol-actions'>").appendTo(tools), quotes = $("<div class='ipsol-quotation-links'>").appendTo(body), list = $("<div class='ipsol-mail-list'>").appendTo(body);
            const group = {key, element, description, counts, status, body, actions, extra, quotes, list, offset: 0, rows: [], extractedRows: new Map(), loaded: false, busy: false, canWrite: false, side: isCustomer ? "customer" : "supplier", generation: 0};
            state.groups.set(key, group);
            element.on("toggle", () => {
                if (!element[0].open || group.busy) return;
                const action = group.unmatched ? (group.loaded ? Promise.resolve() : loadUnmatched(group, true)) : isRFQ && !group.loaded ? loadSupplier(group, true) : hydrateGroup(group);
                action.catch(error => showError(error));
            });
            if (options.open) element.prop("open", true);
            return group;
        }
        function filterSuppliers() {
            const term = String(search?.val() || "").toLowerCase(), status = statusFilter?.val() || "All responses";
            for (const row of state.tiles) state.groups.get(row.supplier)?.element.toggle((!term || `${row.supplier} ${row.email || ""}`.toLowerCase().includes(term)) && (status === "All responses" || status === row.status) && (!unreadOnly?.prop("checked") || row.counts.unread > 0));
        }
        async function loadSuppliers() {
            const [rows, unmatched] = await Promise.all([call("supplier_tiles", {rfq: state.name}), call("unmatched_headers", {rfq: state.name, page_length: 20})]);
            if (state.destroyed) return;
            const open = new Set([...state.groups].filter(([, group]) => group.element[0].open).map(([key]) => key));
            state.tiles = rows; state.groups.clear(); window.ipsol_email_renderer.disposeAll(threads[0]); threads.empty();
            rows.sort((a, b) => (b.counts.unread || 0) - (a.counts.unread || 0) || String(b.counts.last_received || "").localeCompare(String(a.counts.last_received || "")) || a.supplier.localeCompare(b.supplier));
            for (const row of rows) {
                const group = thread(row.supplier, row.supplier);
                group.description.text(row.email || ""); group.counts.text(__("{0} supplier reply(s) · {1} total email(s)", [row.reply_count || 0, row.total || 0]));
                badge(group.status, __(row.status), row.status === "Quotation Received" ? "green" : "orange");
                if (row.counts.unread) badge(group.status, __("{0} new", [row.counts.unread]), "red").addClass("ipsol-supplier-unread");
                for (const quote of row.quotations || []) $("<a>").attr("href", frappe.utils.get_form_link("Supplier Quotation", quote.name)).text(`${quote.name} · ${quote.docstatus ? __("Submitted") : __("Draft")}`).appendTo(group.quotes);
                button(group.actions, "Compose Email", () => compose("new", null, row.supplier), true);
                button(group.actions, "Reply", () => composeLatest(group, "reply")); button(group.actions, "Reply All", () => composeLatest(group, "all"));
                button(group.actions, "Forward conversation", () => compose("conversation", null, row.supplier));
                button(group.extra, "Quotation Received", () => updateResponse(row.supplier, "Quotation Received")); button(group.extra, "Update response", () => updateResponse(row.supplier)); button(group.extra, "Supplier details", () => supplierDetails(row.supplier));
                group.more = button(group.body, "Load more emails", () => loadSupplier(group, false)); group.more.hide();
                if (open.has(row.supplier)) group.element.prop("open", true);
            }
            const group = thread(unmatchedKey, __("Unmatched / Ambiguous Emails"));
            group.unmatched = true; group.prefetched = unmatched; group.canWrite = unmatched.can_write; group.selected = new Set();
            group.description.text(__("Review emails that are linked to this RFQ but have no confirmed supplier assignment."));
            group.counts.text(__("{0} unmatched email(s)", [unmatched.total]));
            badge(group.status, __("Needs review"), "orange");
            if (unmatched.counts?.unread) badge(group.status, __("{0} unread", [unmatched.counts.unread]), "red");
            button(group.actions, "Select all displayed", () => {group.rows.forEach(row => group.selected.add(row.name)); group.list.find("input.ipsol-unmatched-select").prop("checked", true);});
            if (group.canWrite) button(group.actions, "Link selected emails to supplier", () => linkUnmatched(group), true);
            group.more = button(group.body, "Load more emails", () => loadUnmatched(group, false)); group.more.hide();
            if (open.has(unmatchedKey)) group.element.prop("open", true);
            setSummary(rows.reduce((sum, row) => ({unread: sum.unread + row.counts.unread, today: sum.today + row.counts.today}), {unread: 0, today: 0}));
            contextText.text(__("RFQ: {0} · {1} suppliers · Expand a supplier to view its emails and offer attachments", [state.name, rows.length]));
            if (!rows.length) $("<p class='ipsol-empty'>").text(__("Add suppliers to this RFQ to start supplier conversations.")).appendTo(threads);
            filterSuppliers();
        }
        async function loadUnmatched(group, reset) {
            if (group.busy || state.destroyed || state.groups.get(group.key) !== group) return;
            group.busy = true;
            try {
                if (group.loaded && !reset && !group.hasMore) return;
                const result = reset && group.prefetched ? group.prefetched : await call("unmatched_headers", {rfq: state.name, start: reset ? 0 : group.offset, page_length: 20});
                if (state.destroyed || state.groups.get(group.key) !== group) return;
                if (reset) {window.ipsol_email_renderer.disposeAll(group.list[0]); group.list.empty(); group.rows = []; group.offset = 0;}
                group.prefetched = null; group.loaded = true; group.canWrite = result.can_write;
                for (const row of result.rows) {group.rows.push(row); renderMessage(row, group);}
                group.offset += result.rows.length; group.hasMore = result.has_more; group.more.toggle(result.has_more);
                if (!group.rows.length) $("<p class='ipsol-empty'>").text(__("No unmatched emails are currently linked to this RFQ.")).appendTo(group.list);
                if (result.rows.length) {
                    const response = await call("unmatched_messages", {rfq: state.name, communications: JSON.stringify(result.rows.map(row => row.name))});
                    if (state.destroyed || state.groups.get(group.key) !== group) return;
                    for (const detail of response.rows || []) {const row = group.rows.find(row => row.name === detail.name); if (row) fillMessage(row, detail, group);}
                }
            } finally {group.busy = false;}
        }
        function linkUnmatched(group) {
            if (frm.is_dirty()) return frappe.msgprint(__("Save this RFQ first."));
            if (!group.selected.size) return frappe.msgprint(__("Select one or more unmatched emails first."));
            chooseSupplier(async supplierName => {
                for (const communication of group.selected) await frappe.call({method: api + "reassign_supplier", args: {rfq: state.name, supplier: supplierName, communication}});
                await refresh(true);
            });
        }
        async function loadSupplier(group, reset) {
            if (group.busy || state.destroyed) return;
            group.busy = true;
            const generation = ++group.generation;
            try {
                const result = await call("headers", args(group.key, {start: reset ? 0 : group.offset, page_length: 20, include_excluded: state.excluded ? 1 : 0}));
                if (state.destroyed || generation !== group.generation || state.groups.get(group.key) !== group) return;
                group.canWrite = result.can_write; group.side = result.side; group.loaded = true;
                if (reset) {window.ipsol_email_renderer.disposeAll(group.list[0]); group.list.empty(); group.rows = []; group.offset = 0;}
                for (const row of result.rows) {group.rows.push(row); state.rows.set(row.name, row); renderMessage(row, group);}
                group.offset += result.rows.length; group.more.toggle(result.has_more);
                if (!group.rows.length) $("<p class='ipsol-empty'>").text(__("No messages yet. Compose an email or use Search more to find an existing reply.")).appendTo(group.list);
                await hydrateGroup(group, result.rows);
            } finally {group.busy = false;}
        }
        async function loadCustomer(reset) {
            if (state.destroyed || (!reset && state.customerLoading)) return;
            const generation = ++state.customerGeneration, start = reset ? 0 : state.customerOffset;
            state.customerLoading = true; more.prop("disabled", true);
            try {
                const result = await call("headers", args(null, {start, page_length: 20, include_excluded: state.excluded ? 1 : 0}));
                if (state.destroyed || generation !== state.customerGeneration) return;
                state.context = result;
                if (reset) {
                    const open = new Set([...state.groups].filter(([, group]) => group.element[0].open).map(([key]) => key)), initial = !state.groups.size;
                    state.groups.clear(); window.ipsol_email_renderer.disposeAll(threads[0]); threads.empty(); state.rows.clear(); state.customerOffset = 0;
                    if (isCustomer) {
                        thread("customer", __("Customer Email Thread (Inquiry, Clarifications & Quotation)"), {section: true, open: initial || open.has("customer")});
                        thread("internal", __("Internal Team Email Thread (Forwards to CRM & Team)"), {section: true, open: open.has("internal")});
                        thread("other", __("Other Deal Emails"), {section: true, open: open.has("other")});
                    } else thread("supplier", frm.doc.supplier || __("Supplier Conversation"), {open: true});
                }
                for (const group of state.groups.values()) {group.canWrite = result.can_write; group.loaded = false; group.side = result.side; group.list.find(".ipsol-empty").remove();}
                for (const row of result.rows) {
                    if (state.rows.has(row.name)) continue;
                    state.rows.set(row.name, row);
                    const group = state.groups.get(isCustomer ? ui.section(row) : "supplier") || state.groups.get("other");
                    group.rows.push(row); renderMessage(row, group);
                }
                for (const [key, group] of state.groups) {
                    group.total = result.sections?.[key] ?? group.rows.length;
                    updateCustomerGroupCounts(group); group.actions.empty(); group.extra.empty();
                    if (key !== "internal") {button(group.actions, "Reply", () => composeLatest(group, "reply"), true); button(group.actions, "Reply All", () => composeLatest(group, "all"));}
                    if (key !== "internal") button(group.extra, "Forward conversation", () => compose("conversation", null, frm.doc.supplier));
                    if (!group.rows.length && !group.extractedRows.size) $("<p class='ipsol-empty'>").text(__("No emails in this section.")).appendTo(group.list);
                }
                state.customerOffset = start + result.rows.length; more.toggle(result.has_more); setSummary(result.counts);
                contextText.text([result.opportunity ? __("Opportunity: {0}", [result.opportunity]) : `${frm.doctype}: ${state.name}`, result.customer_rfq ? __("Customer RFQ #: {0}", [result.customer_rfq]) : ""].filter(Boolean).join(" · "));
                if (visible()) {
                    await fetchDetails(result.rows, frm.doc.supplier);
                    if (state.destroyed || generation !== state.customerGeneration) return;
                    for (const group of state.groups.values()) await hydrateGroup(group);
                }
            } finally {if (generation === state.customerGeneration) {state.customerLoading = false; more.prop("disabled", false);}}
        }
        function updateCustomerGroupCounts(group) {
            group.status.empty(); badge(group.status, __("{0} emails", [group.total ?? group.rows.length]));
            if (group.extractedRows.size) badge(group.status, __("{0} extracted inquiry(s)", [group.extractedRows.size]), "green");
        }
        async function fetchDetails(rows, supplierName) {
            const pending = new Set();
            const key = row => `${supplierName || ""}:${row.name}`;
            const missing = rows.filter(row => {
                if (row.excluded || state.details.has(row.name)) return false;
                const request = state.detailRequests.get(key(row));
                if (request) {pending.add(request); return false;}
                return true;
            });
            for (let index = 0; index < missing.length; index += 20) {
                const batch = missing.slice(index, index + 20);
                const request = call("messages", args(supplierName, {communications: JSON.stringify(batch.map(row => row.name))})).then(response => {
                    if (!state.destroyed) for (const detail of response.rows || []) state.details.set(detail.name, detail);
                }).finally(() => {for (const row of batch) state.detailRequests.delete(key(row));});
                for (const row of batch) state.detailRequests.set(key(row), request);
                pending.add(request);
            }
            await Promise.all(pending);
        }
        async function hydrateGroup(group, rows = group.rows) {
            if (state.destroyed || !visible() || state.groups.get(group.key) !== group) return;
            if (group.hydrating) {await group.hydrating; return;}
            const work = hydrateRows(group, rows);
            group.hydrating = work;
            try {await work;} finally {group.hydrating = null;}
        }
        async function hydrateRows(group, rows) {
            await fetchDetails(rows, isRFQ ? group.key : frm.doc.supplier);
            if (state.destroyed || state.groups.get(group.key) !== group) return;
            for (const row of rows) {
                const detail = state.details.get(row.name);
                if (detail) {fillMessage(row, detail, group); if (isCustomer && detail.extracted_customer) renderExtracted(row, detail);}
            }
            group.loaded = true;
            const field = isCustomer ? "custom_customer_read" : "custom_rfq_read", unread = rows.filter(row => !row.excluded && row.sent_or_received === "Received" && !Number(row[field]) && !ui.internal(row.sender));
            if (group.element[0].open && group.canWrite && !frm.is_dirty() && unread.length) {
                for (let index = 0; index < unread.length; index += 100) {
                    if (state.destroyed || state.groups.get(group.key) !== group || !visible() || frm.is_dirty() || !group.element[0].open) return;
                    const batch = unread.slice(index, index + 100);
                    const result = await call("set_read_many", args(isRFQ ? group.key : null, {communications: JSON.stringify(batch.map(row => row.name)), read: 1}));
                    if (state.destroyed || state.groups.get(group.key) !== group) return;
                    for (const row of batch) {row[field] = 1; group.list.find(`[data-comm="${row.name}"] .ipsol-unread`).remove();}
                    setSummary({...state.counts, unread: Math.max(0, (state.counts.unread || 0) - (result.updated ?? batch.length))});
                    if (isRFQ) {
                        const supplierRow = state.tiles.find(row => row.supplier === group.key);
                        if (supplierRow) {
                            supplierRow.counts.unread = Math.max(0, (supplierRow.counts.unread || 0) - (result.updated ?? batch.length));
                            group.status.find(".ipsol-supplier-unread").remove();
                            if (supplierRow.counts.unread) badge(group.status, __("{0} new", [supplierRow.counts.unread]), "red").addClass("ipsol-supplier-unread");
                            filterSuppliers();
                        }
                    }
                }
            }
        }
        function renderMessage(row, group, extracted = false) {
            const card = $("<article class='ipsol-mail'>").attr("data-comm", row.name).appendTo(group.list);
            if (extracted) card.attr("data-extracted", "1");
            const header = $("<div class='ipsol-mail-header'>").appendTo(card), top = $("<div class='ipsol-mail-top'>").appendTo(header), text = $("<div>").appendTo(top), actions = $("<div class='ipsol-actions'>").appendTo(top);
            if (isCustomer) {
                $("<div class='ipsol-mail-subject'>").text(row.subject || __("No subject")).appendTo(text);
                const meta = $("<div class='ipsol-mail-meta'>").appendTo(text);
                for (const [label, value] of [["From", row.sender_full_name && row.sender_full_name !== row.sender ? `${row.sender_full_name} <${row.sender}>` : row.sender], ["To", row.recipients], ["CC", row.cc], ["Date & Time", ui.date(row.communication_date || row.creation)]]) {const line = $("<div>").appendTo(meta); $("<strong>").text(__(label) + ": ").appendTo(line); line.append(document.createTextNode(value || "—"));}
                if (row.role_label || extracted) badge(text, __(extracted ? "Extracted Customer Inquiry" : row.role_label), group.key === "internal" ? "orange" : "green");
                if (state.context?.opportunity) $("<span class='ipsol-link-tag'>").text(__("Linked to {0}", [state.context.opportunity])).appendTo(text);
            } else {
                $("<div class='ipsol-mail-sender'>").text(row.sender_full_name || row.sender || __("Unknown Sender")).appendTo(text);
                $("<div class='ipsol-mail-meta'>").text([ui.date(row.communication_date || row.creation), row.subject].filter(Boolean).join(" · ")).appendTo(text);
                const meta = $("<details class='ipsol-mail-meta'>").appendTo(text); $("<summary>").text(__("To: {0} · Show details", [row.recipients || "—"])).appendTo(meta); const table = $("<table>").appendTo(meta);
                for (const [label, value] of [["From", row.sender], ["To", row.recipients], ["CC", row.cc], ["Date", ui.date(row.communication_date || row.creation)], ["Subject", row.subject]]) {const tr = $("<tr>").appendTo(table); $("<td>").text(__(label) + ":").appendTo(tr); $("<td>").text(value || "—").appendTo(tr);}
            }
            const field = isCustomer ? "custom_customer_read" : "custom_rfq_read";
            if (row.sent_or_received === "Received" && !Number(row[field]) && !extracted && !ui.internal(row.sender)) badge(actions, __("NEW"), "red").addClass("ipsol-unread");
            badge(actions, __(row.sent_or_received || "Email"), row.sent_or_received === "Received" ? "green" : "");
            const supplierName = isRFQ ? group.key : frm.doc.supplier;
            if (row.excluded) {
                badge(actions, __("Excluded"), "orange"); button(actions, "Restore", async () => {await call("set_link", args(supplierName, {communication: row.name, action: "restore"})); await refresh(true);});
                $("<div class='ipsol-mail-body'>").text(row.exclusion_reason || __("Excluded from this conversation.")).appendTo(card); return card;
            }
            if (group.unmatched) {
                const label = $("<label class='ipsol-muted'>").appendTo(actions);
                $("<input type='checkbox' class='ipsol-unmatched-select'>").on("change", function () {if (this.checked) group.selected.add(row.name); else group.selected.delete(row.name);}).appendTo(label);
                label.append(document.createTextNode(" " + __("Select to link")));
            } else {
                if (group.key !== "internal") {button(actions, "Reply", () => compose("reply", row.name, supplierName)); button(actions, "Reply All", () => compose("all", row.name, supplierName));}
                button(actions, "Forward", () => compose("forward", row.name, supplierName));
            }
            $("<div class='ipsol-mail-body ipsol-email-loading'>").text(__("Loading email…")).appendTo(card);
            $("<div class='ipsol-mail-files'>").appendTo(card).hide(); $("<div class='ipsol-mail-footer ipsol-actions'>").appendTo(card);
            return card;
        }
        function fillMessage(row, detail, group, card) {
            card = card || group.list.find(`[data-comm="${row.name}"]:not([data-extracted])`).first();
            if (!card.length || card.data("loaded")) return;
            card.data("loaded", true);
            const body = card.find(".ipsol-mail-body").removeClass("ipsol-email-loading"), footer = card.find(".ipsol-mail-footer");
            const preference = state.displayPrefs.get(row.name) || {remote: true, full: isCustomer};
            let remote = preference.remote, full = preference.full;
            let imageControl;
            body.addClass("ipsol-mail-formatted");
            const renderBody = () => {
                const result = window.ipsol_email_renderer.render(body[0], detail.display_html || detail.content || "<em>No message content.</em>", {
                    externalImages: remote, full, files: detail.files || [], title: row.subject || __("Formatted email")
                });
                imageControl?.toggle(result.hasExternalImages);
                return result;
            };
            const presentation = renderBody();
            if (presentation.hasQuoted) {const toggle = button(footer, full ? "Show Latest Only" : "Show Full Thread", () => {full = !full; state.displayPrefs.set(row.name, {full, remote}); renderBody(); toggle.text(__(full ? "Show Latest Only" : "Show Full Thread"));});}
            imageControl = button(footer, remote ? "Hide external email images" : "Show external email images", () => {remote = !remote; state.displayPrefs.set(row.name, {full, remote}); renderBody(); imageControl.text(__(remote ? "Hide external email images" : "Show external email images"));});
            imageControl.toggle(presentation.hasExternalImages);
            const files = card.find(".ipsol-mail-files");
            for (const file of detail.files || []) $("<a target='_blank' rel='noopener noreferrer'>").attr("href", ui.fileURL(file.file_url) || frappe.utils.get_form_link("File", file.name)).text("📎 " + (file.file_name || file.name)).appendTo(files);
            files.toggle((detail.files || []).length > 0);
            const supplierName = isRFQ ? group.key : frm.doc.supplier;
            if (!isCustomer && !group.unmatched && row.sent_or_received === "Received") button(footer, "Analyze response", () => analyzeResponse(row.name, supplierName));
            if (group.canWrite && !group.unmatched && !card.attr("data-extracted")) {
                if (row.sent_or_received === "Received") button(footer, "Mark unread", async () => {await call("set_read", args(supplierName, {communication: row.name, read: 0})); row[isCustomer ? "custom_customer_read" : "custom_rfq_read"] = 0; group.element.prop("open", false); await refresh(true);});
                button(footer, "Exclude email", () => frappe.prompt([{fieldname: "reason", label: __("Reason"), fieldtype: "Small Text", reqd: 1}], async values => {await call("set_link", args(supplierName, {communication: row.name, action: "exclude", reason: values.reason})); await refresh(true);}, __("Exclude email from this conversation")));
            }
            button(footer, "Open original email", () => frappe.set_route("Form", "Communication", row.name));
        }
        function renderExtracted(source, detail) {
            const group = state.groups.get("customer"), original = detail.extracted_customer;
            if (!group || group.list.find(`[data-comm="${source.name}"][data-extracted]`).length) return;
            group.list.find(".ipsol-empty").remove();
            const row = {...source, ...original, name: source.name, section: "customer", sent_or_received: "Received", custom_customer_read: 1};
            group.extractedRows.set(source.name, row); updateCustomerGroupCounts(group);
            const card = renderMessage(row, group, true); fillMessage(row, {...row, files: detail.files}, group, card);
        }
        async function compose(mode, communication, supplierName, options = {}) {
            if (frm.is_dirty()) return frappe.msgprint(__("Save your document before composing an email."));
            const values = await call("compose_context", args(supplierName, {mode, communication}));
            if (state.destroyed || frm.doc.name !== state.name || frm.is_dirty()) return frappe.msgprint(__("The document changed while preparing this email. Open and save the original document first."));
            return window.ipsol_conversation_composer(frm, values, mode, {...options, supplier: supplierName}, () => {if (!state.destroyed) refresh(true);});
        }
        async function composeLatest(group, mode) {
            const latest = group.rows.find(row => !row.excluded && row.sent_or_received === "Received" && !ui.internal(row.sender)) || [...group.extractedRows.values()].find(row => !row.excluded) || group.rows.find(row => !row.excluded && ui.section(row) !== "internal");
            if (!latest) return compose("new", null, isRFQ ? group.key : frm.doc.supplier);
            return compose(mode, latest.name, isRFQ ? group.key : frm.doc.supplier);
        }
        async function emailQuotation() {
            if (frm.is_dirty()) return frappe.msgprint(__("Save your quotation before composing an email."));
            const values = await call("compose_context", args(null, {mode: "new"}));
            if (state.destroyed || frm.doc.name !== state.name || frm.is_dirty()) return frappe.msgprint(__("The document changed while preparing this email. Open and save the original document first."));
            values.subject = `${__("Quotation")} ${state.name}${state.context?.customer_rfq ? ` [RFQ # ${state.context.customer_rfq}]` : ""}`;
            values.message = "<p>Dear Sir / Madam,</p><p>Please find attached our quotation for your review.</p><p>We look forward to your feedback.</p>";
            return window.ipsol_conversation_composer(frm, values, "new", {title: "Send Quotation by Email", attach_document_print: true}, () => refresh(true));
        }
        function chooseSupplier(action) {frappe.prompt([{fieldname: "supplier", label: __("Supplier"), fieldtype: "Select", options: state.tiles.map(row => row.supplier).join("\n"), reqd: 1}], values => action(values.supplier), __("Select supplier"));}
        function linkEmail(supplierName) {
            if (isRFQ && !supplierName) return chooseSupplier(linkEmail);
            frappe.prompt([{fieldname: "communication", fieldtype: "Link", options: "Communication", label: __("Email"), reqd: 1}, {fieldname: "reason", fieldtype: "Small Text", label: __("Reason")}], async values => {await call("set_link", args(supplierName, {...values, action: "include"})); await refresh(true);}, __("Link email to this conversation"));
        }
        function findCandidates(supplierName) {
            if (isRFQ && !supplierName) return chooseSupplier(findCandidates);
            frappe.prompt([{fieldname: "reference", fieldtype: "Data", label: __("Customer or supplier RFQ reference"), default: frm.doc.custom_customer_rfq_number || state.name, reqd: 1}], async values => {
                const result = await call("candidates", args(supplierName, values));
                const dialog = new frappe.ui.Dialog({title: __("Review matching emails"), size: "large", fields: [{fieldname: "results", fieldtype: "HTML"}]}), wrapper = dialog.fields_dict.results.$wrapper;
                $("<p class='text-muted'>").text(result.explanation).appendTo(wrapper);
                for (const row of result.rows) {
                    const item = $("<div class='border rounded p-3 mb-2'>").appendTo(wrapper); $("<strong>").text(row.subject || row.name).appendTo(item); $("<p class='small'>").text(row.sender + " · " + ui.date(row.communication_date || row.creation)).appendTo(item);
                    const actions = $("<div class='ipsol-actions'>").appendTo(item);
                    button(actions, "Open original email", () => frappe.set_route("Form", "Communication", row.name));
                    button(actions, "Link to conversation", async () => {await call("set_link", args(supplierName, {communication: row.name, action: "include", reason: "Reviewed RFQ reference match"})); item.remove(); await refresh(true);});
                }
                if (!result.rows.length) $("<p>").text(__("No unlinked matching emails found. Use Link email after reviewing the original Communication.")).appendTo(wrapper);
                dialog.show();
            }, __("Search more emails"));
        }
        async function updateResponse(supplierName, status) {
            if (frm.is_dirty()) return frappe.msgprint(__("Save this RFQ first."));
            if (!status) return frappe.prompt([{fieldname: "status", label: __("Supplier response"), fieldtype: "Select", options: "Will Quote\nQuotation Received\nTechnical Clarification\nNo Stock\nNo Quote\nNot Our Product\nInvalid Email\nDiscontinued Product\nDo Not Contact", reqd: 1}], values => updateResponse(supplierName, values.status), __("Record supplier response"));
            const result = (await frappe.call({method: "ipsol_rfq_manager.supplier_development.set_response", args: {rfq: state.name, supplier: supplierName, status}, freeze: true})).message;
            frappe.show_alert({message: result.supplier_quotation ? __("{0} · {1} attachments linked", [result.supplier_quotation, result.attached || 0]) : __("Supplier response updated."), indicator: "green"}); await refresh(true);
        }
        async function supplierDetails(supplierName) {
            const values = {rfq: state.name, supplier: supplierName};
            const [statsResult, healthResult] = await Promise.all([frappe.call({method: "ipsol_rfq_manager.supplier_development.performance", args: values}), frappe.call({method: "ipsol_rfq_manager.supplier_development.email_health", args: values})]);
            const stats = statsResult.message, health = healthResult.message, dialog = new frappe.ui.Dialog({title: supplierName, fields: [{fieldname: "details", fieldtype: "HTML"}]}), wrapper = dialog.fields_dict.details.$wrapper;
            $("<p>").text((health.email || "") + " · " + health.status).appendTo(wrapper); $("<p>").text(__("{0} submitted RFQs · {1} recorded responses · {2} quotations received", [stats.submitted_rfqs, stats.recorded_responses, stats.recorded_quotations])).appendTo(wrapper);
            button(wrapper, "Open Supplier", () => frappe.set_route("Form", "Supplier", supplierName));
            button(wrapper, "Correct email address", () => frappe.prompt([{fieldname: "email", fieldtype: "Data", options: "Email", label: __("Supplier email"), default: health.email, reqd: 1}], async updated => {await frappe.call({method: "ipsol_rfq_manager.supplier_development.correct_email", args: {...values, email: updated.email}}); dialog.hide(); await refresh(true);})); dialog.show();
        }
        async function analyzeResponse(communication, supplierName) {
            const result = await call("analyze_response", args(supplierName, {communication})), dialog = new frappe.ui.Dialog({title: __("Response suggestions"), fields: [{fieldname: "suggestions", fieldtype: "HTML"}]}), target = dialog.fields_dict.suggestions.$wrapper;
            $("<p>").text(__("Review the email before applying a suggested response.")).appendTo(target);
            for (const status of result.suggestions || []) {if (isRFQ) button(target, status, async () => {await updateResponse(supplierName, status); dialog.hide();}); else $("<p>").text(__(status)).appendTo(target);}
            if (!result.suggestions?.length) $("<p>").text(__("No clear status found; review manually.")).appendTo(target); dialog.show();
        }
        async function syncOfferAttachments() {
            if (frm.is_dirty()) return frappe.msgprint(__("Save the quotation first."));
            let attached = 0;
            for (const rfq of [...new Set((frm.doc.items || []).map(row => row.request_for_quotation).filter(Boolean))]) attached += (await frappe.call({method: "ipsol_rfq_manager.supplier_development.sync_offer_attachments", args: {rfq, supplier: frm.doc.supplier, quotation: state.name}, freeze: true})).message.attached;
            frappe.show_alert({message: __("{0} attachments linked.", [attached]), indicator: "green"}); if (attached) await frm.reload_doc();
        }
        async function refresh(force) {
            if (state.destroyed || state.busy || frm.is_dirty() || (!force && !canRefresh())) return;
            state.busy = true; errorArea.empty().hide();
            try {if (isRFQ) await loadSuppliers(); else await loadCustomer(true);} catch (error) {showError(error);} finally {state.busy = false;}
        }
        state.refresh = refresh; state.timer = setInterval(() => refresh(false), 30000);
        state.realtime = data => {if (data.doctype === frm.doctype && data.name === state.name) refresh(false);}; frappe.realtime.on("ipsol_conversation_changed", state.realtime);
        tab.tab_link?.on("shown.bs.tab.ipsolConversation", () => refresh(true)); tab.tab_link?.on("click.ipsolConversation", () => setTimeout(() => {if (visible()) refresh(true);}, 0));
        refresh(true);
    }
})();
