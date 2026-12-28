const OUTREACH_API = "ipsol_comms.services.outreach.";
frappe.ui.form.on("Outreach Settings", {
    refresh(frm) {
        frm.add_custom_button(__("Import Contacts"), () => {
            if (!frm.doc.import_file) return frappe.msgprint(__("Attach the contact list in 'Contact list (Excel or CSV)' and save first."));
            frappe.call({method: OUTREACH_API + "import_contacts", freeze: true, freeze_message: __("Importing contacts...")})
                .then(r => { frappe.msgprint({title: __("Import finished"), message: (r.message.summary || "").replace(/\n/g, "<br>")}); frm.reload_doc(); });
        }, __("Set-up"));
        frm.add_custom_button(__("Create Accounts for All CRM Companies"), () => {
            frappe.call({method: OUTREACH_API + "create_accounts"}).then(() =>
                frappe.msgprint(__("Creating one Outreach Account per CRM company in the background. Refresh the Outreach Account list in a few minutes.")));
        }, __("Set-up"));
        frm.add_custom_button(__("Apply Caller Rules"), () => {
            frappe.call({method: OUTREACH_API + "reassign_callers", freeze: true}).then(r =>
                frappe.msgprint(__("{0} companies re-assigned to their caller.", [r.message])));
        }, __("Set-up"));
        ["intro", "visit", "profile"].forEach(kind => {
            frm.add_custom_button(__("Send me a test: {0}", [kind]), () => {
                frappe.call({method: OUTREACH_API + "send_test", args: {kind}, freeze: true}).then(r =>
                    frappe.show_alert({message: __("Test sent to {0}", [r.message]), indicator: "green"}));
            }, __("Test"));
        });
        frm.add_custom_button(__("Open Outreach List"), () => frappe.set_route("List", "Outreach Account"));
    },
});
