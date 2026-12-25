frappe.ui.form.on("Quick Payment", {
    setup(frm) {
        frm.set_query("bank_account", () => ({filters: {company: frm.doc.company || undefined, is_group: 0,
            account_type: ["in", ["Bank", "Cash"]]}}));
        frm.set_query("against_name", () => ({filters: {docstatus: 1,
            ...(frm.doc.against_doctype.endsWith("Invoice") ? {outstanding_amount: [">", 0]}
                : {status: ["not in", ["Completed", "Closed", "Cancelled"]]})}}));
    },
    payment_type(frm) {
        frm.set_value("against_doctype", frm.doc.payment_type === "Pay Supplier" ? "Purchase Invoice" : "Sales Invoice");
        frm.set_value("against_name", "");
    },
    against_doctype(frm) { frm.set_value("against_name", ""); },
    against_name(frm) {
        if (!frm.doc.against_name) return;
        frappe.call({method: "ipsol_comms.services.payments.against_details",
                     args: {doctype: frm.doc.against_doctype, name: frm.doc.against_name}}).then(r => {
            const d = r.message || {};
            frm.set_value({company: d.company, party: d.party, party_currency: d.currency,
                           outstanding: d.outstanding, trade_file: d.case_no});
            if (!frm.doc.amount) frm.set_value("amount", d.outstanding);
        });
    },
    refresh(frm) {
        if (frm.doc.payment_entry)
            frm.add_custom_button(__("Open Payment Entry"), () => frappe.set_route("Form", "Payment Entry", frm.doc.payment_entry));
        if (frm.is_new()) frm.set_intro(__("Pick the order or invoice, the bank and the amount, then Submit. Advance, CAD and LC tracking update by themselves."), "blue");
    }
});
