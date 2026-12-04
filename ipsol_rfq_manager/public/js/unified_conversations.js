/* App-owned conversations: a single implementation for every transaction tab. */
(() => {
    if (window.ipsolUnifiedConversationsLoaded) return;
    window.ipsolUnifiedConversationsLoaded = true;
    const customer = ["Lead", "Opportunity", "Quotation", "Sales Order", "Delivery Note", "Sales Invoice"];
    const supplier = ["Request for Quotation", "Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice"];
    const api = "ipsol_rfq_manager.unified_conversations.";
    const call = async (method, args) => (await frappe.call({method: api + method, args})).message;
    const button = (parent, label, action, primary = false) => $("<button type='button' class='btn btn-sm mr-2 mb-2'>")
        .addClass(primary ? "btn-primary" : "btn-default").text(__(label)).on("click", async function () {
            if (this.disabled) return;
            this.disabled = true;
            try { await action(); } finally { this.disabled = false; }
        }).appendTo(parent);
    let active = null;

    function dispose(removePanel = false) {
        if (!active) return;
        clearInterval(active.timer);
        frappe.realtime.off("ipsol_conversation_changed", active.realtime);
        active.destroyed = true;
        if (removePanel) active.panel.remove();
        active = null;
    }
    frappe.router.on("change", () => dispose());

    function adminUser() {
        return (frappe.user_roles || []).includes("System Manager");
    }

    function notice(frm, message) {
        frm.__ipsol_conversation_notice?.remove();
        frm.__ipsol_conversation_notice = null;
        if (!message) return;
        // Keep this outside the old HTML field: a disabled app must not replace
        // or erase the user's still-active legacy conversation controller.
        const parent = frm.layout?.wrapper || frm.page?.main;
        if (parent) frm.__ipsol_conversation_notice = $("<div class='alert alert-warning ipsol-conversation-notice' role='status'>")
            .text(message).prependTo(parent);
    }

    function tabFor(frm, name) {
        return (frm.layout?.tabs || []).find(tab => tab.df?.fieldname === name && tab.df.fieldtype === "Tab Break");
    }

    function legacyCustomerHost(frm) {
        if (!customer.includes(frm.doctype)) return null;
        const field = frm.fields_dict.custom_customer_email_threads;
        const tab = tabFor(frm, "custom_customer_conversation");
        // Match the known legacy layout, not similarly named business fields.
        return field?.df?.fieldtype === "HTML" && tab && field.tab === tab && !tab.df.hidden && !field.df.hidden ? field : null;
    }

    function labelAppTab(frm, settings) {
        const tab = tabFor(frm, "ipsol_conversation_tab");
        if (!tab) return;
        if (tab.__ipsol_original_label === undefined) tab.__ipsol_original_label = tab.df.label;
        const label = settings ? "Conversation Settings" : tab.__ipsol_original_label;
        tab.df.label = label;
        tab.label = label;
        // Tab.refresh() updates visibility, but does not render the label again.
        tab.tab_link.find(".nav-link").text(__(label, null, frm.doctype));
    }

    for (const dt of [...customer, ...supplier]) {
        frappe.ui.form.on(dt, {refresh(frm) {
            const enabled = [true, 1, "1"].includes(frappe.boot.ipsol_customer_conversation_app);
            notice(frm);
            frm.toggle_display("ipsol_conversation_tab", enabled);
            if (!enabled) {
                if (active?.frm === frm) dispose(true);
                labelAppTab(frm, false);
                frm.toggle_display("ipsol_conversation", false);
                if (adminUser()) notice(frm, __("The app conversation interface is disabled. Set ipsol_customer_conversation_app to 1 in site configuration, clear the site cache, and reload ERPNext. Existing Client Scripts are separate; do not disable them before switching."));
                return;
            }
            const legacy = legacyCustomerHost(frm);
            const appField = frm.fields_dict.ipsol_conversation;
            const field = legacy || (appField?.df?.fieldtype === "HTML" ? appField : null);
            labelAppTab(frm, !!legacy);
            // Retain the tab's RFQ reference, company and counter fields. Only
            // the duplicate app HTML is hidden when the known legacy host wins.
            frm.toggle_display("ipsol_conversation", !legacy);
            if (!field?.$wrapper?.length) {
                if (active?.frm === frm) dispose(true);
                notice(frm, adminUser()
                    ? __("Conversation fields are unavailable. Complete the ipsol_rfq_manager site migration, clear the site cache, and reload ERPNext. Do not add another Client Script.")
                    : __("The conversation interface is unavailable. Ask your administrator to complete the app update."));
                return;
            }
            if (frm.is_new()) {
                if (active?.frm === frm) dispose(true);
                field.$wrapper.empty().append($("<p class='text-muted'>").text(__("Save this document to load its conversation.")));
                return;
            }
            if (active?.frm === frm && active.name === frm.doc.name && field.$wrapper[0].contains(active.panel[0])) {
                active.refresh(false);
                return;
            }
            dispose();
            mount(frm, field.$wrapper);
        }});
    }

    async function openComposer(frm, values, mode, options = {}, onClose) {
            const allowed = (frappe.boot.email_accounts || []).filter(account => account.enable_outgoing && values.senders.some(sender => sender.toLowerCase() === (account.email_id || "").toLowerCase())).map(account => account.email_id);
            if (!allowed.length) return frappe.msgprint(__("You do not have an outgoing email account for this company. Ask your administrator to assign it."));
            class CompanyComposer extends frappe.views.CommunicationComposer {
                get_fields() {
                    const fields = super.get_fields();
                    this.user_email_accounts = allowed;
                    this.sender = allowed[0];
                    const sender = fields.find(field => field.fieldname === "sender");
                    if (sender) sender.options = allowed;
                    return fields;
                }
                setup_recipients_if_reply() {
                    if (!this.dialog) return;
                    this.dialog.set_value("recipients", values.recipients ? values.recipients.split(", ") : []);
                    this.dialog.set_value("cc", values.cc ? values.cc.split(", ") : []);
                    this.dialog.set_value("bcc", []);
                }
                async set_values() {
                    await super.set_values();
                    if (!allowed.includes(this.dialog.get_value("sender"))) await this.dialog.set_value("sender", allowed[0]);
                    this.setup_recipients_if_reply();
                }
                send_action() {
                    if (!allowed.includes(this.dialog.get_value("sender"))) return frappe.msgprint(__("Choose an outgoing account for this company."));
                    return super.send_action();
                }
            }
            const composer = new CompanyComposer({frm, doc: frm.doc, subject: values.subject, recipients: values.recipients, cc: values.cc, bcc: "", message: values.message,
                sender: allowed[0], last_email: values.last_email, is_a_reply: ["reply", "all"].includes(mode), reply_all: false, forward: ["forward", "conversation"].includes(mode), attachments: values.attachments, selected_attachments: new Set(values.attachments.map(file => file.name)), attach_document_print: !!options.attach_document_print});
            composer.render_attachment_rows();
            composer.dialog.$wrapper.one("hidden.bs.modal", () => {if (onClose) onClose();});
            return composer;
    }

    window.ipsol_conversations = window.ipsol_conversations || {};
    window.ipsol_conversations.compose = async function (frm, options = {}) {
        const dt = options.doctype || frm.doctype;
        const name = options.name || frm.doc.name;
        if (frm.is_dirty()) return frappe.msgprint(__("Save the document before composing."));
        if (dt !== frm.doctype || name !== frm.doc.name) {
            await frappe.set_route("Form", dt, name);
            frm = window.cur_frm;
            if (!frm || frm.doctype !== dt || frm.doc.name !== name) return frappe.msgprint(__("Open the selected document before composing."));
        }
        const values = await call("compose_context", {doctype: dt, name, supplier: options.supplier || frm.doc.supplier, mode: "new"});
        for (const field of ["subject", "message", "recipients"]) if (options[field] !== undefined) values[field] = options[field];
        return openComposer(frm, values, "new", options);
    };

    function mount(frm, host) {
        host.empty();
        const panel = $("<section class='ipsol-conversations'>").appendTo(host);
        const state = {frm, name: frm.doc.name, panel, supplier: frm.doc.supplier || null, offset: 0, busy: false, destroyed: false, excluded: false, rows: new Map(), canWrite: false};
        active = state;
        const args = extra => ({doctype: frm.doctype, name: state.name, supplier: state.supplier, ...extra});
        const isRFQ = frm.doctype === "Request for Quotation";
        const toolbar = $("<div class='d-flex flex-wrap align-items-center mb-2'>").appendTo(panel);
        const summary = $("<div class='text-muted small mb-3'>").appendTo(panel);
        const errorArea = $("<div class='alert alert-warning ipsol-conversation-error' role='alert'>").appendTo(panel).hide();
        const tiles = $("<div class='row mb-3'>").appendTo(panel);
        const heading = $("<h5>").appendTo(panel);
        const list = $("<div>").appendTo(panel);
        const more = button(panel, "Load more", () => load(false));
        const isVisible = () => !state.destroyed && window.cur_frm === frm && frm.doc.name === state.name && panel.is(":visible") && !document.hidden;
        const canRefresh = () => isVisible() && !frm.is_dirty() && !state.busy && state.offset <= 40 && !$(".modal:visible").length && !list.find("details[open]").length;
        const setSummary = counts => {
            state.counts = counts;
            summary.text(__("{0} unread · {1} received today · Refreshes every 30 seconds while this tab is open", [counts.unread || 0, counts.today || 0]));
        };
        button(toolbar, "Compose", () => compose("new"), true);
        button(toolbar, "Refresh", () => refresh(true));
        button(toolbar, "Find by RFQ reference", findCandidates);
        button(toolbar, "Link email", () => frappe.prompt([
            {fieldname: "communication", fieldtype: "Link", options: "Communication", label: __("Email"), reqd: 1},
            {fieldname: "reason", fieldtype: "Small Text", label: __("Reason")}
        ], async values => {
            if (!state.supplier && isRFQ) return frappe.msgprint(__("Open a supplier tile first."));
            await call("set_link", args({...values, action: "include"}));
            await refresh(true);
        }, __("Link email to this conversation")));
        button(toolbar, "Forward conversation", () => compose("conversation"));
        if (frm.doctype === "Supplier Quotation" && frm.doc.docstatus === 0) button(toolbar, "Sync offer attachments", async () => {
            if (frm.is_dirty()) return frappe.msgprint(__("Save the quotation first."));
            const rfqs = [...new Set((frm.doc.items || []).map(row => row.request_for_quotation).filter(Boolean))];
            let attached = 0;
            for (const rfq of rfqs) {
                const result = await frappe.call({method: "ipsol_rfq_manager.supplier_development.sync_offer_attachments", args: {rfq, supplier: frm.doc.supplier, quotation: frm.doc.name}, freeze: true});
                attached += result.message.attached;
            }
            frappe.show_alert({message: __("{0} attachments linked.", [attached]), indicator: "green"});
            if (attached) await frm.reload_doc();
        });
        const excluded = $("<label class='small ml-2'><input type='checkbox'> </label>").append(document.createTextNode(__("Show excluded emails"))).appendTo(toolbar);
        excluded.find("input").on("change", function () {state.excluded = this.checked; load(true);});
        if (isRFQ) button(toolbar, "Correct supplier link", () => frappe.prompt([
            {fieldname: "communication", fieldtype: "Link", options: "Communication", label: __("RFQ email"), reqd: 1, get_query: () => ({filters: {reference_doctype: "Request for Quotation", reference_name: state.name}})},
            {fieldname: "supplier", fieldtype: "Link", options: "Supplier", label: __("Correct supplier"), reqd: 1, get_query: () => ({filters: {name: ["in", frm.doc.suppliers.map(row => row.supplier)]}})}
        ], async values => {await call("reassign_supplier", {rfq: state.name, ...values}); await refresh(true);}, __("Correct supplier assignment")));
        if (isRFQ) button(toolbar, "All suppliers", async () => {state.supplier = null; list.empty(); heading.empty(); more.hide(); await loadTiles();});

        async function loadTiles() {
            const rows = await call("supplier_tiles", {rfq: state.name});
            if (state.destroyed) return;
            tiles.empty();
            let total = 0, today = 0;
            for (const row of rows) {
                total += row.counts.unread; today += row.counts.today;
                const col = $("<div class='col-md-6 col-xl-4 mb-2'>").appendTo(tiles);
                const tile = $("<div class='border rounded p-3 h-100'>").appendTo(col);
                $("<strong class='d-block'>").text(row.supplier).appendTo(tile);
                $("<span class='indicator-pill my-2'>").addClass(row.status === "Quotation Received" ? "green" : "orange").text(__(row.status)).appendTo(tile);
                $("<div class='small text-muted mb-2'>").text(__("{0} unread · {1} today", [row.counts.unread, row.counts.today])).appendTo(tile);
                for (const quote of row.quotations) {
                    $("<a class='d-block mb-1'>").attr("href", frappe.utils.get_form_link("Supplier Quotation", quote.name)).text(`${quote.name} · ${quote.docstatus ? __("Submitted") : __("Draft")}`).appendTo(tile);
                }
                button(tile, "Open conversation", async () => {state.supplier = row.supplier; tiles.hide(); heading.text(row.supplier); await load(true);});
                button(tile, "Update response", () => frappe.prompt([{fieldname: "status", label: __("Supplier response"), fieldtype: "Select", options: ["Will Quote", "Quotation Received", "Technical Clarification", "No Stock", "No Quote", "Not Our Product", "Invalid Email", "Discontinued Product", "Do Not Contact"].join("\n"), reqd: 1}], async values => {
                    if (frm.is_dirty()) return frappe.msgprint(__("Save this RFQ first."));
                    await frappe.call({method: "ipsol_rfq_manager.supplier_development.set_response", args: {rfq: state.name, supplier: row.supplier, status: values.status}, freeze: true});
                    await loadTiles();
                }, __("Record supplier response")));
                button(tile, "Supplier details", async () => {
                    const args = {rfq: state.name, supplier: row.supplier};
                    const results = await Promise.all([
                        frappe.call({method: "ipsol_rfq_manager.supplier_development.performance", args}),
                        frappe.call({method: "ipsol_rfq_manager.supplier_development.email_health", args})
                    ]);
                    const stats = results[0].message, health = results[1].message;
                    const dialog = new frappe.ui.Dialog({title: row.supplier, fields: [{fieldname: "details", fieldtype: "HTML"}]});
                    const wrapper = dialog.fields_dict.details.$wrapper;
                    $("<p>").text(health.email + " · " + health.status).appendTo(wrapper);
                    $("<p>").text(__("{0} submitted RFQs · {1} recorded responses · {2} quotations received", [stats.submitted_rfqs, stats.recorded_responses, stats.recorded_quotations])).appendTo(wrapper);
                    button(wrapper, "Open Supplier", () => frappe.set_route("Form", "Supplier", row.supplier));
                    button(wrapper, "Correct email address", () => frappe.prompt([{fieldname: "email", fieldtype: "Data", options: "Email", label: __("Supplier email"), default: health.email, reqd: 1}], async values => {
                        await frappe.call({method: "ipsol_rfq_manager.supplier_development.correct_email", args: {...args, email: values.email}});
                        dialog.hide();
                        frappe.show_alert({message: __("Supplier email updated. Review the RFQ supplier row before sending again."), indicator: "green"});
                    }));
                    dialog.show();
                });
                button(tile, "Quotation Received", async () => {
                    if (frm.is_dirty()) return frappe.msgprint(__("Save this RFQ first."));
                    const result = (await frappe.call({method: "ipsol_rfq_manager.supplier_development.set_response", args: {rfq: state.name, supplier: row.supplier, status: "Quotation Received"}, freeze: true})).message;
                    frappe.show_alert({message: __("Draft: {0}. {1} attachments linked.", [result.supplier_quotation, result.attached || 0]), indicator: "green"});
                    await loadTiles();
                });
            }
            if (!state.supplier) {tiles.show(); setSummary({unread: total, today});}
        }

        async function load(reset, quiet = false) {
            if (state.busy || state.destroyed || (isRFQ && !state.supplier)) return;
            state.busy = true;
            try {
                const start = reset ? 0 : state.offset;
                const result = await call("headers", args({start, page_length: 40, include_excluded: state.excluded ? 1 : 0}));
                if (state.destroyed) return;
                const fingerprint = JSON.stringify(result.rows.map(row => [row.name, row.custom_customer_read, row.custom_rfq_read, row.excluded]));
                if (quiet && fingerprint === state.fingerprint) {setSummary(result.counts); return;}
                if (reset) {list.empty(); state.rows.clear(); state.offset = 0;}
                state.canWrite = result.can_write;
                state.side = result.side;
                state.fingerprint = fingerprint;
                for (const row of result.rows) {
                    state.rows.set(row.name, row);
                    renderMessage(row);
                }
                state.offset += result.rows.length;
                setSummary(result.counts);
                more.toggle(result.has_more);
                if (!state.offset) $("<p class='text-muted'>").text(__("No linked emails. Use Find by RFQ reference or Link email to connect an existing conversation.")).appendTo(list);
            } finally {state.busy = false;}
        }

        function renderMessage(row) {
            const card = $("<details class='border rounded mb-2 p-3'>").appendTo(list);
            const title = $("<summary style='cursor:pointer'>").appendTo(card);
            const field = state.side === "customer" ? "custom_customer_read" : "custom_rfq_read";
            $("<strong>").text(row.subject || __("No subject")).appendTo(title);
            if (row.sent_or_received === "Received" && !Number(row[field])) $("<span class='indicator-pill red ml-2'>").text(__("Unread")).appendTo(title);
            if (row.excluded) $("<span class='indicator-pill orange ml-2'>").text(__("Excluded")).appendTo(title);
            $("<div class='small text-muted mt-1'>").text([row.sender, row.sent_or_received, row.communication_date || row.creation].filter(Boolean).join(" · ")).appendTo(title);
            const actions = $("<div class='mt-2'>").appendTo(card);
            const body = $("<div class='mt-2'>").appendTo(card);
            if (row.excluded) {
                $("<p>").text(row.exclusion_reason || __("Excluded from this conversation. The original email is retained.")).appendTo(body);
                button(actions, "Restore", async () => {await call("set_link", args({communication: row.name, action: "restore"})); await load(true);});
                return;
            }
            let loaded = false;
            card.on("toggle", async () => {
                if (!card[0].open || loaded) return;
                loaded = true;
                try {
                    const detail = await call("message", args({communication: row.name}));
                    if (state.destroyed) return;
                    const parsed = new DOMParser().parseFromString(detail.content || "", "text/html");
                    parsed.querySelectorAll("script,style,iframe,object,embed,link,meta,form,input,button,base").forEach(node => node.remove());
                    parsed.querySelectorAll("*").forEach(node => [...node.attributes].forEach(attribute => {
                        if (/^on/i.test(attribute.name) || ["src", "srcset", "style", "formaction"].includes(attribute.name)) node.removeAttribute(attribute.name);
                        if (["href", "xlink:href"].includes(attribute.name) && !/^https?:|^mailto:/i.test(attribute.value)) node.removeAttribute(attribute.name);
                    }));
                    $("<iframe title='Email content' sandbox='' referrerpolicy='no-referrer' class='w-100 border-0'>").css({height: "360px", background: "white"})
                        .attr("srcdoc", `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:"><style>body{font:14px/1.5 sans-serif;color:#222;overflow-wrap:anywhere}table{max-width:100%}blockquote{margin-left:1em;border-left:2px solid #ccc;padding-left:1em}</style>${parsed.body.innerHTML}`).appendTo(body);
                    for (const file of detail.files || []) {
                        $("<a class='d-block mt-1'>").attr("href", frappe.utils.get_form_link("File", file.name)).text(file.file_name).appendTo(body);
                    }
                    if (state.canWrite && row.sent_or_received === "Received" && !Number(row[field])) {
                        await call("set_read", args({communication: row.name, read: 1}));
                        row[field] = 1;
                        title.find(".indicator-pill.red").remove();
                        setSummary({...state.counts, unread: Math.max(0, state.counts.unread - 1)});
                    }
                } catch (error) {loaded = false; throw error;}
            });
            for (const [label, mode] of [["Reply", "reply"], ["Reply All", "all"], ["Forward", "forward"]]) button(actions, label, () => compose(mode, row.name));
            if (state.side === "supplier" && row.sent_or_received === "Received") button(actions, "Analyze response", async () => {
                const result = await call("analyze_response", args({communication: row.name}));
                const dialog = new frappe.ui.Dialog({title: __("Response suggestions"), fields: [{fieldname: "suggestions", fieldtype: "HTML"}]});
                const wrapper = dialog.fields_dict.suggestions.$wrapper;
                $("<p>").text(__("Free keyword rules suggest these responses. Review the email before applying a status.")).appendTo(wrapper);
                for (const status of result.suggestions || []) {
                    if (isRFQ) button(wrapper, status, async () => {await frappe.call({method: "ipsol_rfq_manager.supplier_development.set_response", args: {rfq: state.name, supplier: state.supplier, status}, freeze: true}); dialog.hide(); await loadTiles();});
                    else $("<p>").text(__(status)).appendTo(wrapper);
                }
                if (!result.suggestions.length) $("<p>").text(__("No clear status found; review manually.")).appendTo(wrapper);
                dialog.show();
            });
            if (state.canWrite) {
                if (row.sent_or_received === "Received") button(actions, "Mark unread", async () => {await call("set_read", args({communication: row.name, read: 0})); await load(true);});
                button(actions, "Exclude", () => frappe.prompt([{fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1}], async values => {
                    await call("set_link", args({communication: row.name, action: "exclude", reason: values.reason}));
                    await load(true);
                }, __("Exclude email from this conversation")));
            }
        }

        async function compose(mode, communication) {
            if (isRFQ && !state.supplier) return frappe.msgprint(__("Open a supplier tile first."));
            if (frm.is_dirty()) return frappe.msgprint(__("Save your document before composing an email."));
            const values = await call("compose_context", args({mode, communication}));
            return openComposer(frm, values, mode, {}, () => {if (!state.destroyed) refresh(true);});
        }

        async function findCandidates() {
            if (isRFQ && !state.supplier) return frappe.msgprint(__("Open a supplier tile first."));
            frappe.prompt([{fieldname: "reference", fieldtype: "Data", label: __("Exact customer or supplier RFQ reference"), default: frm.doc.custom_customer_rfq_number || state.name, reqd: 1}], async values => {
                const result = await call("candidates", args(values));
                const dialog = new frappe.ui.Dialog({title: __("Review matching emails"), size: "large", fields: [{fieldname: "results", fieldtype: "HTML"}]});
                const wrapper = dialog.fields_dict.results.$wrapper;
                $("<p class='text-muted'>").text(result.explanation).appendTo(wrapper);
                for (const row of result.rows) {
                    const item = $("<div class='border rounded p-2 mb-2'>").appendTo(wrapper);
                    $("<strong class='d-block'>").text(row.subject || row.name).appendTo(item);
                    $("<p class='small'>").text(row.sender + " · " + (row.communication_date || row.creation)).appendTo(item);
                    button(item, "Review email", () => frappe.set_route("Form", "Communication", row.name));
                    button(item, "Link to conversation", async () => {await call("set_link", args({communication: row.name, action: "include", reason: "Reviewed exact RFQ reference match"})); item.remove(); await load(true);});
                }
                if (!result.rows.length) $("<p>").text(__("No unlinked email matches all three checks. You can use Link email after reviewing the source Communication." )).appendTo(wrapper);
                dialog.show();
            }, __("Find existing emails"));
        }

        async function refresh(force) {
            if (state.destroyed || state.busy || (!force && !canRefresh())) return;
            errorArea.empty().hide();
            try {
                if (isRFQ && !state.supplier) await loadTiles();
                else await load(true, !force);
            } catch (error) {
                if (state.destroyed) return;
                errorArea.show();
                $("<p class='mb-2'>").text(adminUser()
                    ? __("The conversation could not be loaded. Retry; if it fails again, check the request error, company permissions and app migration.")
                    : __("The conversation could not be loaded. Retry or ask your administrator for help.")).appendTo(errorArea);
                button(errorArea, "Retry", () => refresh(true));
            }
        }
        state.refresh = refresh;
        state.timer = setInterval(() => refresh(false).catch(() => {}), 30000);
        state.realtime = data => {if (data.doctype === frm.doctype && data.name === state.name) refresh(false).catch(() => {});};
        frappe.realtime.on("ipsol_conversation_changed", state.realtime);
        more.hide();
        refresh(true);
    }
})();
