frappe.ui.form.on("Expense Entry", {
    setup(frm) {
        frm.set_query("paid_from", () => ({filters: {company: frm.doc.company, is_group: 0,
            account_type: ["in", ["Bank", "Cash"]]}}));
        frm.set_query("cost_center", () => ({filters: {company: frm.doc.company, is_group: 0}}));
    },
    onload(frm) {
        if (frm.is_new() && !frm.doc.company) frm.set_value("company", frappe.defaults.get_user_default("Company"));
    },
    refresh(frm) {
        if (frm.doc.journal_entry)
            frm.add_custom_button(__("Open Journal Entry"), () => frappe.set_route("Form", "Journal Entry", frm.doc.journal_entry));
    },
    expense_type(frm) { frm.set_value("cost_center", ""); }
});
