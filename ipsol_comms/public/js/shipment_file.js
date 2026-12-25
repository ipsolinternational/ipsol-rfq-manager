frappe.ui.form.on("Shipment File", {
    refresh(frm) {
        if (frm.is_new()) return;
        if (!frm.is_dirty() && window.ipsolComms?.renderCaseConversation) window.ipsolComms.renderCaseConversation(frm);
        const print = format => frappe.utils.print("Shipment File", frm.doc.name, format, null, null, null);
        frm.add_custom_button(__("Packing List"), () => print("IPSOL Packing List"), __("Print"));
        frm.add_custom_button(frm.doc.mode === "Air" ? __("Draft AWB Instruction") : __("Draft BL Instruction"),
            () => print(frm.doc.mode === "Air" ? "IPSOL Draft AWB Instruction" : "IPSOL Draft BL Instruction"), __("Print"));
        if (frm.doc.sales_invoice) {
            frm.add_custom_button(__("Open Commercial Invoice"), () => frappe.set_route("Form", "Sales Invoice", frm.doc.sales_invoice));
        } else if (frm.doc.sales_order) {
            frm.add_custom_button(__("Create Commercial Invoice"), () =>
                frappe.call({method: "ipsol_comms.services.shipping.make_commercial_invoice",
                             args: {shipment_file: frm.doc.name}, freeze: true})
                    .then(r => r.message && frappe.set_route("Form", "Sales Invoice", r.message))).addClass("btn-primary");
        }
        frm.add_custom_button(__("CIPL set (PDF to sign & stamp)"), () =>
            frappe.call({method: "ipsol_comms.services.shipping.cipl_pdf", args: {shipment_file: frm.doc.name}, freeze: true,
                         freeze_message: __("Building CI + PL + BL/AWB draft…")})
                .then(r => { if (r.message) { window.open(r.message.file_url);
                    if (r.message.bank_set_url) window.open(r.message.bank_set_url); frm.reload_doc(); } }), __("Print"));
        frm.add_custom_button(__("Share documents for review"), () => ipsolShareDocs(frm)).addClass("btn-primary");
        if (frm.doc.sales_order) frm.add_custom_button(__("Open Sales Order"), () => frappe.set_route("Form", "Sales Order", frm.doc.sales_order));
        if (frm.doc.indent_order) frm.add_custom_button(__("Open Indent Order"), () => frappe.set_route("Form", "Indent Order", frm.doc.indent_order));
        const t = frm.doc;
        frm.dashboard.set_headline(__("{0} packages · net {1} kg · gross {2} kg · {3} m³{4}", [t.total_packages || 0,
            flt(t.total_net_weight, 2), flt(t.total_gross_weight, 2), flt(t.total_cbm, 3),
            t.mode === "Air" ? " · " + __("chargeable {0} kg", [flt(t.chargeable_weight, 2)]) : ""]));
    }
});

function ipsolShareDocs(frm) {
    frappe.call({method: "ipsol_comms.services.shipping.review_pack", args: {shipment_file: frm.doc.name}, freeze: true,
                 freeze_message: __("Building the document set…")}).then(r => {
        const p = r.message;
        if (!p) return;
        const c = p.customer, f = p.forwarder, pk = p.pack;
        const bank = pk.bank_form ? `<p>${__("Bank form")}: <a href="${pk.bank_form_url}" target="_blank">${pk.bank_form}</a> · `
            + `<a href="${pk.bank_set_url}" target="_blank">${__("Bank set (form + CI + PL)")}</a> - ${__("print, sign, stamp and take to the bank with the original BL / HAWB.")}</p>`
            : `<p>${__("No bank form: wire-transfer order (Proforma Invoice at readiness is enough).")}</p>`;
        const d = new frappe.ui.Dialog({title: __("Share documents for review"), size: "extra-large", fields: [
            {fieldtype: "HTML", options: `<p><a href="${pk.file_url}" target="_blank">${__("Document set")} (${pk.documents.join(" + ")})</a></p>${bank}`},
            {fieldtype: "Section Break", label: __("To the customer (reply-all on the case)")},
            {fieldname: "c_send", fieldtype: "Check", label: __("Send to customer"), default: c.to ? 1 : 0},
            {fieldname: "c_sender", fieldtype: "Data", label: __("From"), default: c.sender},
            {fieldname: "c_to", fieldtype: "Data", label: __("To"), default: c.to},
            {fieldname: "c_cc", fieldtype: "Data", label: __("CC"), default: c.cc},
            {fieldname: "c_subject", fieldtype: "Data", label: __("Subject"), default: c.subject},
            {fieldname: "c_body", fieldtype: "Text Editor", label: __("Message"), default: c.body},
            {fieldtype: "Section Break", label: __("To the forwarder")},
            {fieldname: "f_send", fieldtype: "Check", label: __("Send to forwarder"), default: f.to ? 1 : 0},
            {fieldname: "f_to", fieldtype: "Data", label: __("To"), default: f.to},
            {fieldname: "f_cc", fieldtype: "Data", label: __("CC"), default: f.cc},
            {fieldname: "f_subject", fieldtype: "Data", label: __("Subject"), default: f.subject},
            {fieldname: "f_body", fieldtype: "Text Editor", label: __("Message"), default: f.body},
        ], primary_action_label: __("Send"), primary_action(v) {
            const send = (to, cc, subject, body, reply) => frappe.call({method: "ipsol_comms.services.dispatch.send_conversation",
                args: {doctype: "Opportunity", name: p.opportunity, sender: v.c_sender, to, cc, subject, body_html: body,
                       attachments: JSON.stringify(p.files), reply_to_communication: reply || null, reply_mode: reply ? "replyall" : null}});
            const jobs = [];
            if (v.c_send && v.c_to) jobs.push(send(v.c_to, v.c_cc, v.c_subject, v.c_body, c.reply_to));
            if (v.f_send && v.f_to) jobs.push(send(v.f_to, v.f_cc, v.f_subject, v.f_body, null));
            if (!jobs.length) { frappe.msgprint(__("Nothing selected to send.")); return; }
            Promise.all(jobs).then(() => { d.hide(); frappe.show_alert({message: __("Queued - see the case conversation"), indicator: "green"}); });
        }});
        d.show();
    });
}
