// CAD Collection and Advance Payment: case conversation + quick links.
["CAD Collection", "Advance Payment"].forEach(doctype => frappe.ui.form.on(doctype, {
    refresh(frm) {
        if (frm.is_new()) return;
        if (!frm.is_dirty() && window.ipsolComms?.renderCaseConversation) window.ipsolComms.renderCaseConversation(frm);
        if (frm.doc.sales_order)
            frm.add_custom_button(__("Open Sales Order"), () => frappe.set_route("Form", "Sales Order", frm.doc.sales_order));
        if (doctype === "Advance Payment" && frm.doc.outstanding)
            frm.dashboard.set_headline(__("Outstanding {0} · {1}", [format_currency(frm.doc.outstanding, frm.doc.currency), frm.doc.status]),
                frm.doc.status === "Fully Paid" ? "green" : "orange");
    }
}));
