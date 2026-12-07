/* Keep ERPNext's native status indicator. Display email numbers in separate columns. */
frappe.listview_settings["Opportunity"] = frappe.listview_settings["Opportunity"] || {};
(function (settings) {
    settings.add_fields = [...new Set([...(settings.add_fields || []),
        "custom_customer_rfq_number", "custom_customer_quotation_deadline",
        "custom_unread_emails", "custom_emails_today", "custom_last_email_received"])];
    settings.formatters = settings.formatters || {};
    const previousUnread = settings.formatters.custom_unread_emails;
    settings.formatters.custom_unread_emails = (value, df, doc) => {
        if (previousUnread) return previousUnread(value, df, doc);
        const count = Math.max(0, Number(value || 0));
        return count ? `<span class="ipsol-unread">${count} unread</span>` : "0";
    };
    const previousToday = settings.formatters.custom_emails_today;
    settings.formatters.custom_emails_today = (value, df, doc) => {
        if (previousToday) return previousToday(value, df, doc);
        return String(Math.max(0, Number(value || 0)));
    };
    const originalOnload = settings.onload;
    settings.onload = function (list) {
        list.method = "ipsol_comms.services.personal_list.get";
        if (originalOnload) originalOnload.call(this, list);
        list.page.add_inner_button(__("Team Dashboard"), () => window.ipsolComms?.dashboard("Opportunity"));
        if (!list.__ipsol_counter_listener && frappe.realtime?.on) {
            list.__ipsol_counter_listener = true;
            let pending = null;
            frappe.realtime.on("ipsol_comms_counter_update", (event) => {
                if (event?.doctype !== "Opportunity") return;
                if (pending) clearTimeout(pending);
                pending = setTimeout(() => {
                    pending = null;
                    list.last_args = null;
                    if (list.refresh) list.refresh();
                }, 1500);
            });
        }
    };
    // Deliberately NO get_indicator override: native Open/Quotation/Lost/etc.
    // status stays visible and filterable in the standard ERPNext list view.
})(frappe.listview_settings["Opportunity"]);
