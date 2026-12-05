/* Original no-reply reminder action, with one separately addressed email per supplier. */
(() => {
    if (window.ipsol_conversation_reminders) return;
    const ui = window.ipsol_conversation_ui;
    const call = async (method, args) => (await frappe.call({method: "ipsol_rfq_manager.unified_conversations." + method, args})).message;
    const eligible = row => !row.reply_count && !(row.quotations || []).length && ["Awaiting Reply", "Will Quote"].includes(row.status) && ui.addresses(row.email).some(email => !ui.internal(email));
    window.ipsol_conversation_reminders = async function (frm, rows, afterSend) {
        if (frm.is_dirty()) return frappe.msgprint(__("Save this RFQ first."));
        const available = rows.filter(eligible);
        if (!available.length) return frappe.msgprint(__("There are no suppliers awaiting a quotation without recorded replies."));
        const base = {doctype: "Request for Quotation", name: frm.doc.name};
        const context = await call("compose_context", {...base, supplier: available[0].supplier, mode: "new"});
        if (frm.doc.name !== base.name || frm.doctype !== base.doctype || frm.is_dirty()) return frappe.msgprint(__("Open and save the original RFQ before sending reminders."));
        const allowed = (frappe.boot.email_accounts || []).filter(row => row.enable_outgoing && context.senders.includes((row.email_id || "").toLowerCase())).map(row => row.email_id);
        if (!allowed.length) return frappe.msgprint(__("Choose an outgoing account for this company."));
        const selection = new Set(available.map(row => row.supplier));
        const completed = new Set();
        let busy = false, dialog;
        dialog = new frappe.ui.Dialog({title: __("Send quotation reminders — one email per supplier"), size: "large", fields: [
            {fieldname: "sender", label: __("From"), fieldtype: "Select", options: allowed.join("\n"), default: allowed[0], reqd: 1,
                onchange: () => {if (dialog) dialog.set_value("signature", context.signatures?.[String(dialog.get_value("sender") || "").toLowerCase()] || "");}},
            {fieldname: "subject", label: __("Subject"), fieldtype: "Data", default: `Re: ${frm.doc.name} — Request for Quotation`, reqd: 1},
            {fieldname: "message", label: __("Reminder message"), fieldtype: "Text Editor", reqd: 1,
                default: `<p>Dear Sir / Madam,</p><p>Gentle reminder regarding our RFQ ${ui.escape(frm.doc.name)}.</p><p>Please share your quotation, including prices, delivery time and quotation validity. Kindly advise if any clarification is required.</p>`},
            {fieldname: "suppliers", fieldtype: "HTML"},
            {fieldname: "include_signature", label: __("Include signature"), fieldtype: "Check", default: 1},
            {fieldname: "signature", label: __("Signature"), fieldtype: "Text Editor", default: context.signatures?.[allowed[0].toLowerCase()] || "", depends_on: "include_signature"},
            {fieldname: "include_history", label: __("Include each supplier's previous emails"), fieldtype: "Check", default: 1}
        ], primary_action_label: __("Send Selected Reminders"), primary_action: async values => {
            if (busy || frm.is_dirty()) return;
            if (!selection.size) return frappe.msgprint(__("Select at least one supplier."));
            if (!allowed.includes(values.sender)) return frappe.msgprint(__("Choose an outgoing account for this company."));
            busy = true; dialog.get_primary_btn().prop("disabled", true);
            let queued = 0, skipped = 0;
            const failed = [];
            try {
                const current = new Map((await call("supplier_tiles", {rfq: base.name})).map(row => [row.supplier, row]));
                for (const supplier of [...selection]) {
                    if (completed.has(supplier)) {selection.delete(supplier); continue;}
                    const row = current.get(supplier);
                    if (!row || !eligible(row)) {selection.delete(supplier); skipped++; continue;}
                    try {
                        const scoped = await call("compose_context", {...base, supplier, mode: "new"});
                        if (frm.doc.name !== base.name || frm.doctype !== base.doctype || frm.is_dirty()) throw new Error(__("RFQ changed; reopen reminders after saving"));
                        if (!scoped.senders.includes(values.sender.toLowerCase())) throw new Error(__("Outgoing account unavailable"));
                        const recipient = ui.addresses(row.email).find(email => !ui.internal(email));
                        let content = values.message + (values.include_signature ? "<br>" + (values.signature || "") : "");
                        if (values.include_history) content += (await call("history", {...base, supplier})).html;
                        if (frm.doc.name !== base.name || frm.doctype !== base.doctype || frm.is_dirty()) throw new Error(__("RFQ changed; reopen reminders after saving"));
                        const response = await frappe.call({method: "frappe.core.doctype.communication.email.make", args: {...base, sender: values.sender, recipients: recipient, subject: values.subject, content, send_email: 1}});
                        selection.delete(supplier); completed.add(supplier); queued++;
                        if (response.message?.name) {
                            try {await call("set_link", {...base, supplier, communication: response.message.name, action: "include", reason: "Quotation reminder"});}
                            catch (error) {failed.push(`${supplier}: ${__("Email queued; review its supplier link.")}`);}
                        }
                    } catch (error) {failed.push(`${supplier}: ${error.message || __("Could not queue reminder")}`);}
                }
                renderSelection();
                frappe.msgprint({title: __("Reminder result"), message: ui.escape(__("{0} reminders queued. {1} suppliers skipped because their response changed.", [queued, skipped])) + (failed.length ? "<p>" + failed.map(ui.escape).join("<br>") + "</p>" : "")});
                if (!selection.size) dialog.hide();
                if (queued && afterSend) afterSend();
            } finally {busy = false; dialog.get_primary_btn().prop("disabled", false);}
        }});
        dialog.$wrapper.addClass("ipsol-conversation-composer");
        function renderSelection() {
            const area = dialog.fields_dict.suppliers.$wrapper.empty();
            $("<p class='text-muted'>").text(__("Unmatched emails are excluded. Review them before sending reminders. Each selected supplier receives a separate email.")).appendTo(area);
            const all = $("<label>").appendTo(area);
            const remaining = available.filter(row => !completed.has(row.supplier));
            $("<input type='checkbox'>").prop("checked", remaining.length > 0 && remaining.every(row => selection.has(row.supplier))).on("change", function () {selection.clear(); if (this.checked) remaining.forEach(row => selection.add(row.supplier)); renderSelection();}).appendTo(all);
            all.append(document.createTextNode(" " + __("Select all")));
            const list = $("<div class='ipsol-attachment-options'>").appendTo(area);
            for (const row of remaining) {
                const label = $("<label>").appendTo(list);
                $("<input type='checkbox'>").prop("checked", selection.has(row.supplier)).on("change", function () {if (this.checked) selection.add(row.supplier); else selection.delete(row.supplier);}).appendTo(label);
                $("<span>").text(`${row.supplier} · ${row.email}`).appendTo(label);
            }
        }
        dialog.show(); renderSelection(); return dialog;
    };
})();
