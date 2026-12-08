frappe.ui.form.on("Indent Order", {
    refresh(frm) {
        if (frm.is_new()) return;
        if (!frm.is_dirty() && window.ipsolComms?.renderCaseConversation) window.ipsolComms.renderCaseConversation(frm);
        if (frm.doc.sales_invoice) {
            frm.add_custom_button(__("Open Commission Invoice"), () => frappe.set_route("Form", "Sales Invoice", frm.doc.sales_invoice));
        } else if (frm.doc.status === "Customer Paid Principal") {
            frm.add_custom_button(__("Create Commission Invoice"), () =>
                frappe.call({method: "ipsol_comms.services.accounting.make_commission_invoice",
                             args: {indent_order: frm.doc.name}, freeze: true})
                    .then(r => r.message && frappe.set_route("Form", "Sales Invoice", r.message))).addClass("btn-primary");
        }
        if (frm.doc.opportunity)
            frm.add_custom_button(__("Open Opportunity"), () => frappe.set_route("Form", "Opportunity", frm.doc.opportunity));
    },
    commission_percent(frm) { frm.trigger("calc"); },
    order_value(frm) { frm.trigger("calc"); },
    calc(frm) {
        if (frm.doc.commission_basis === "Percentage")
            frm.set_value("commission_amount", flt(frm.doc.order_value * frm.doc.commission_percent / 100, 2));
    }
});
