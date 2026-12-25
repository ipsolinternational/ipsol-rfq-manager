frappe.listview_settings["Outreach Account"] = {
    add_fields: ["status", "next_call_on", "caller"],
    get_indicator(doc) {
        const colors = {"Not Contacted": "gray", "Intro Email Sent": "blue", "Visit Email Sent": "blue",
            "Replied": "orange", "Called": "cyan", "Call Back Later": "yellow", "Visit Scheduled": "purple",
            "Profile & Data Shared": "purple", "Prequalified": "green", "Inquiry Received": "orange",
            "Opportunity Created": "green", "Not Interested": "red", "Bounced": "red", "Unsubscribed": "red",
            "Not a Fit": "darkgrey"};
        return [__(doc.status), colors[doc.status] || "gray", "status,=," + doc.status];
    },
    onload(list) {
        list.page.add_inner_button(__("My Calls Today"), () => {
            list.filter_area.clear(false).then(() => {
                list.filter_area.add([
                    ["Outreach Account", "caller", "=", frappe.session.user],
                    ["Outreach Account", "next_call_on", "<=", frappe.datetime.get_today()],
                    ["Outreach Account", "status", "not in", ["Not Interested", "Not a Fit", "Unsubscribed", "Bounced", "Opportunity Created"]],
                ]);
                list.sort_selector.set_value("priority", "asc");
            });
        });
        list.page.add_inner_button(__("My Companies"), () => {
            list.filter_area.clear(false).then(() => list.filter_area.add([["Outreach Account", "caller", "=", frappe.session.user]]));
        });
    },
};
