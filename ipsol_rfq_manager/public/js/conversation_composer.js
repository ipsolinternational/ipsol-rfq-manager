/* IPSOL email composer: explicit signature and selected/full-thread controls. */
(() => {
    if (window.ipsol_conversation_composer) return;
    const ui = window.ipsol_conversation_ui;
    const call = async (method, args) => (await frappe.call({method: "ipsol_rfq_manager.unified_conversations." + method, args})).message;
    window.ipsol_conversation_composer = async function (frm, values, mode, options = {}, afterSend) {
        const allowed = (frappe.boot.email_accounts || []).filter(account => account.enable_outgoing && (values.senders || []).some(sender => sender.toLowerCase() === (account.email_id || "").toLowerCase())).map(account => account.email_id);
        if (!allowed.length) return frappe.msgprint(__("You do not have an outgoing email account for this company. Ask your administrator to assign it."));
        const args = {doctype: frm.doctype, name: frm.doc.name, supplier: options.supplier || frm.doc.supplier || undefined};
        const sameDocument = () => frm.doctype === args.doctype && frm.doc.name === args.name;
        const signatureFor = sender => values.signatures?.[String(sender || "").toLowerCase()] || "";
        const selected = values.selected_html || "";
        let fullHistory = null, busy = false, dialog;
        const files = new Map([...(values.attachments || []), ...(values.selected_files || [])].map(file => [file.name, file]));
        const selectedFiles = new Set(["forward", "conversation"].includes(mode) ? (values.attachments || []).map(file => file.name) : []);
        const isReply = ["reply", "all"].includes(mode);
        const customer = ["Lead", "Opportunity", "Quotation", "Sales Order", "Delivery Note", "Sales Invoice"].includes(frm.doctype);
        const titles = {new: "Compose Email", reply: "Reply", all: "Reply All", forward: "Forward Email", conversation: "Forward Conversation"};
        const formats = frappe.meta?.get_print_formats?.(frm.doctype) || ["Standard"];
        const fields = [
            {fieldname: "sender", label: __("From"), fieldtype: "Select", options: allowed.join("\n"), default: allowed.includes(values.default_sender) ? values.default_sender : allowed[0], reqd: 1,
                onchange: () => {if (dialog) dialog.set_value("signature", signatureFor(dialog.get_value("sender")));}},
            {fieldname: "recipients", label: __("To"), fieldtype: "MultiSelect Pills", default: ui.addresses(values.recipients), reqd: 1, ignore_validation: true},
            {fieldname: "cc", label: __("CC"), fieldtype: "MultiSelect Pills", default: ui.addresses(values.cc), ignore_validation: true},
            {fieldname: "bcc", label: __("BCC"), fieldtype: "MultiSelect Pills", ignore_validation: true},
            {fieldname: "subject", label: __("Subject"), fieldtype: "Data", default: values.subject, reqd: 1},
            {fieldname: "content", label: __("Message"), fieldtype: "Text Editor", default: ["forward", "conversation"].includes(mode) ? "" : (values.message || "")},
            {fieldname: "include_signature", label: __("Include signature"), fieldtype: "Check", default: 1},
            {fieldname: "signature", label: __("Signature"), fieldtype: "Text Editor", default: signatureFor(allowed.includes(values.default_sender) ? values.default_sender : allowed[0]), depends_on: "include_signature"},
            {fieldname: "include_selected_thread", label: __("Include the selected email with its complete thread below my message"), fieldtype: "Check", default: selected && mode !== "new" && mode !== "conversation" ? 1 : 0, hidden: selected ? 0 : 1},
            {fieldname: "include_full_history", label: customer ? __("Include the ENTIRE customer thread instead") : __("Include the ENTIRE supplier conversation instead"), fieldtype: "Check", default: mode === "conversation" ? 1 : 0,
                description: __("Includes each email once, newest first. Replaces the selected-email option."), onchange: () => updateHistoryPreview()},
            {fieldname: "history_preview", fieldtype: "HTML"},
            {fieldname: "attach_document_print", label: __("Attach Document Print"), fieldtype: "Check", default: options.attach_document_print ? 1 : 0},
            {fieldname: "print_format", label: __("Select Print Format"), fieldtype: "Select", options: formats.join("\n"), default: frm.meta?.default_print_format || formats[0] || "Standard", depends_on: "attach_document_print"},
            {fieldname: "select_attachments", label: __("Attachments"), fieldtype: "HTML"}
        ];
        dialog = new frappe.ui.Dialog({title: __(options.title || titles[mode] || "Compose Email"), size: "large", fields,
            primary_action_label: __("Send Email"), primary_action: async current => {
                if (busy) return;
                if (!sameDocument()) return frappe.msgprint(__("Open the original document before sending this email."));
                if (frm.is_dirty()) return frappe.msgprint(__("Save your document before sending an email."));
                const sender = current.sender;
                if (!allowed.includes(sender)) return frappe.msgprint(__("Choose an outgoing account for this company."));
                const parsed = field => ui.addresses(Array.isArray(current[field]) ? current[field].join(",") : current[field]);
                const to = parsed("recipients"), cc = parsed("cc"), bcc = parsed("bcc");
                if (!to.length) return frappe.msgprint(__("Enter at least one email address in To."));
                if (isReply && to.some(email => allowed.some(account => account.toLowerCase() === email))) return frappe.msgprint(__("Review To: the reply currently addresses your own outgoing mailbox."));
                busy = true; dialog.get_primary_btn().prop("disabled", true);
                try {
                    let content = current.content || "";
                    const signature = current.signature || "";
                    if (current.include_signature && signature) content += "<br>" + signature;
                    if (current.include_full_history) content += (await getHistory()).html;
                    else if (current.include_selected_thread) content += selected;
                    if (!sameDocument() || frm.is_dirty()) return frappe.msgprint(__("The document changed while preparing this email. Reopen the composer after saving."));
                    if (!ui.plain(content).trim() && !selectedFiles.size && !current.attach_document_print) return frappe.msgprint(__("Write a message or choose an attachment."));
                    const response = await frappe.call({method: "frappe.core.doctype.communication.email.make", args: {
                        doctype: args.doctype, name: args.name, sender, recipients: to.join(", "), cc: cc.join(", "), bcc: bcc.join(", "),
                        subject: current.subject, content, send_email: 1, attachments: [...selectedFiles],
                        in_reply_to: isReply ? values.last_email?.name || null : null,
                        print_format: current.attach_document_print ? current.print_format || "Standard" : null,
                        print_letterhead: current.attach_document_print ? 1 : 0,
                    }, freeze: true});
                    const communication = response.message?.name;
                    if (communication && options.supplier) {
                        // Delivery has already been queued; a metadata failure must not
                        // invite a second Send click and duplicate the outgoing email.
                        try {await call("set_link", {...args, communication, action: "include", reason: "Sent from the supplier conversation"});}
                        catch (error) {frappe.msgprint(__("Email queued. Its supplier link needs review in Communication: {0}", [communication]));}
                    }
                    dialog.hide();
                    frappe.show_alert({message: __("Email queued for sending."), indicator: "green"});
                    if (afterSend) afterSend();
                } finally {busy = false; dialog.get_primary_btn().prop("disabled", false);}
            }});
        dialog.$wrapper.addClass("ipsol-conversation-composer");
        async function getHistory() {
            if (!fullHistory) fullHistory = await call("history", args);
            for (const file of fullHistory.files || []) files.set(file.name, file);
            return fullHistory;
        }
        async function updateHistoryPreview() {
            if (!dialog?.fields_dict.history_preview) return;
            const target = dialog.fields_dict.history_preview.$wrapper.empty();
            const details = $("<details>").appendTo(target);
            $("<summary>").text(__("Show the selected email with its thread")).appendTo(details);
            const content = $("<div class='ipsol-history-preview'>").appendTo(details);
            if (dialog.get_value("include_full_history")) {
                content.text(__("Loading conversation…"));
                try {const history = await getHistory(); content.html(ui.safeHTML(history.html)); details.find("summary").text(__("Show complete conversation ({0} emails)", [history.count])); renderFiles();}
                catch (error) {content.text(__("The conversation could not be loaded. Clear the option or try again."));}
            } else content.html(ui.safeHTML(selected || "<p>No email selected.</p>"));
        }
        function renderFiles() {
            const target = dialog.fields_dict.select_attachments.$wrapper.empty();
            $("<strong>").text(__("Attachments")).appendTo(target);
            const choices = $("<div class='ipsol-attachment-options'>").appendTo(target);
            for (const file of files.values()) {
                const label = $("<label>").appendTo(choices);
                $("<input type='checkbox'>").prop("checked", selectedFiles.has(file.name)).on("change", function () {if (this.checked) selectedFiles.add(file.name); else selectedFiles.delete(file.name);}).appendTo(label);
                $("<span>").text(file.file_name || file.name).appendTo(label);
            }
            $("<button type='button' class='btn btn-default btn-sm'>").text(__("Add attachment")).on("click", () => new frappe.ui.FileUploader({doctype: args.doctype, docname: args.name, make_attachments_public: false,
                on_success(file) {files.set(file.name, file); selectedFiles.add(file.name); renderFiles();}})).appendTo(target);
        }
        for (const file of frm.attachments?.get_attachments?.() || []) if (file.name) files.set(file.name, file);
        dialog.show(); renderFiles(); await updateHistoryPreview();
        return dialog;
    };
})();
