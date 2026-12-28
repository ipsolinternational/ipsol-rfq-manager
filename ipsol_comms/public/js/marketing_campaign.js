frappe.ui.form.on("Marketing Campaign", {
    refresh(frm) {
        if (frm.is_new()) return;
        frm.add_custom_button(__("Add Visit Report"), () =>
            frappe.new_doc("Customer Visit", {campaign: frm.doc.name, company: frm.doc.company})).addClass("btn-primary");
        frm.add_custom_button(__("Visits"), () => frappe.set_route("List", "Customer Visit", {campaign: frm.doc.name}), __("View"));
        frm.add_custom_button(__("New Bulletin to Campaign Contacts"), () =>
            frappe.new_doc("Marketing Bulletin", {campaign: frm.doc.name, audience: "Campaign Contacts", company: frm.doc.company}), __("View"));
        frm.add_custom_button(__("Refresh Dashboard"), () => render(frm));
        render(frm);
    },
});

function render(frm) {
    const wrapper = frm.get_field("dashboard_html").$wrapper;
    wrapper.html(`<div class="text-muted">${__("Loading...")}</div>`);
    frappe.call({method: "ipsol_comms.services.marketing.campaign_dashboard", args: {campaign: frm.doc.name}})
        .then(r => wrapper.html(r.message || ""));
}
