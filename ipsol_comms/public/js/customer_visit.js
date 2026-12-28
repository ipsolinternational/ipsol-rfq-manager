const MKT_API = "ipsol_comms.services.marketing.";

frappe.ui.form.on("Customer Visit", {
    setup(frm) {
        frm.set_query("campaign", () => ({filters: {status: ["!=", "Completed"]}}));
    },
    onload(frm) {
        if (frm.is_new() && !frm.doc.campaign) {
            frappe.db.get_list("Marketing Campaign", {filters: {status: "Active"}, fields: ["name"],
                order_by: "start_date desc", limit: 1}).then(rows => {
                if (rows.length && !frm.doc.campaign) frm.set_value("campaign", rows[0].name);
            });
        }
    },
    refresh(frm) {
        frm.set_intro("");
        if (frm.is_new()) {
            frm.set_intro(__("Fill the key persons met and today's discussion, then Save. The thank-you email is prepared automatically for you to check and send."), "blue");
            return;
        }
        const sent = !!frm.doc.email_sent_on;
        if (!sent) {
            frm.add_custom_button(__("Send Thank-you Email"), () => {
                frappe.confirm(__("Send the thank-you email now from your mailbox to the key persons? Automatic follow-ups will start."), () => {
                    const go = () => frappe.call({method: MKT_API + "send_thank_you", args: {visit: frm.doc.name},
                        freeze: true, freeze_message: __("Sending...")}).then(r => {
                        frappe.show_alert({message: __("Sent to {0}", [r.message.to]), indicator: "green"}, 7);
                        frm.reload_doc();
                    });
                    frm.is_dirty() ? frm.save().then(go) : go();
                });
            }).addClass("btn-primary");
            frm.add_custom_button(__("Prepare Email Again"), () => {
                frappe.confirm(__("Rebuild the email from the template? Your edits to the email will be replaced."), () =>
                    frappe.call({method: MKT_API + "prepare_email", args: {visit: frm.doc.name}}).then(() => frm.reload_doc()));
            }, __("Email"));
            frm.set_intro(__("Check the thank-you email at the bottom, edit if needed, then click <b>Send Thank-you Email</b>."), "orange");
        } else if (frm.doc.status === "Following Up") {
            frm.set_intro(__("Thank-you email sent. Next automatic follow-up: {0}. Follow-ups stop by themselves when {1} replies or sends an inquiry.",
                [frappe.datetime.str_to_user(frm.doc.next_follow_up_on) || "-", frm.doc.organization_name]), "green");
            frm.add_custom_button(__("Stop Follow-ups"), () => frappe.prompt(
                {fieldname: "reason", fieldtype: "Data", label: __("Reason"), reqd: 1},
                v => frappe.call({method: MKT_API + "stop_follow_ups", args: {visit: frm.doc.name, reason: v.reason}}).then(() => frm.reload_doc()),
                __("Stop automatic follow-ups")), __("Email"));
        } else if (["Stopped", "Replied"].includes(frm.doc.status)) {
            frm.add_custom_button(__("Resume Follow-ups"), () =>
                frappe.call({method: MKT_API + "resume_follow_ups", args: {visit: frm.doc.name}}).then(() => frm.reload_doc()), __("Email"));
        }
        if (!frm.doc.customer) {
            frm.add_custom_button(__("Create Customer"), () =>
                frappe.call({method: MKT_API + "create_customer", args: {visit: frm.doc.name}, freeze: true}).then(r => {
                    frappe.show_alert({message: __("Customer {0} created", [r.message]), indicator: "green"});
                    frm.reload_doc();
                }), __("Create"));
        }
        if (frm.doc.opportunity) {
            frm.add_custom_button(__("Open Inquiry"), () => frappe.set_route("Form", "Opportunity", frm.doc.opportunity));
        } else {
            frm.add_custom_button(__("Inquiry Received (create Opportunity)"), () =>
                frappe.call({method: MKT_API + "create_opportunity", args: {visit: frm.doc.name}, freeze: true}).then(r =>
                    frappe.set_route("Form", "Opportunity", r.message)), __("Create"));
        }
        if (frm.doc.campaign) {
            frm.add_custom_button(__("Campaign Dashboard"), () => frappe.set_route("Form", "Marketing Campaign", frm.doc.campaign));
        }
        frm.add_custom_button(__("Next Visit Report"), () => frappe.new_doc("Customer Visit", {campaign: frm.doc.campaign, company: frm.doc.company}));
    },
    customer(frm) {
        if (frm.doc.customer) frm.set_value("prospect_name", "");
    },
});
