frappe.ui.form.on("Trade File", {
    refresh(frm) {
        if (frm.doc.opportunity)
            frm.add_custom_button(__("Open Opportunity"), () => frappe.set_route("Form", "Opportunity", frm.doc.opportunity));
    }
});
