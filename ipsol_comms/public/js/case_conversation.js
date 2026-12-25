// Customer documents without their own script: show the case's customer
// conversation and a "Send ... to Customer" button once submitted.
["Delivery Note", "Sales Invoice"].forEach(doctype => frappe.ui.form.on(doctype, {
    refresh(frm) {
        if (frm.is_new() || !window.ipsolComms?.renderCaseConversation) return;
        if (!frm.is_dirty()) window.ipsolComms.renderCaseConversation(frm);
        if (frm.doc.docstatus === 1)
            frm.add_custom_button(doctype === "Sales Invoice" ? __("Send Invoice to Customer") : __("Send Delivery Note"),
                () => window.ipsolComms.sendDocument(frm));
    }
}));
