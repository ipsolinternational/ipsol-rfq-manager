frappe.ui.form.on("Marketing Settings", {
    refresh(frm) {
        frm.add_custom_button(__("Send Due Follow-ups Now"), () =>
            frappe.call({method: "ipsol_comms.services.marketing.run_follow_ups_now", freeze: true}).then(r =>
                frappe.msgprint(__("{0} follow-up email(s) sent.", [(r.message || {}).sent || 0]))));
        frm.add_custom_button(__("Customer Visits"), () => frappe.set_route("List", "Customer Visit"));
    },
});
