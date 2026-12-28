/* Preserve ERPNext Draft/Submitted/Cancelled status in RFQ list view. */
frappe.listview_settings["Request for Quotation"] = frappe.listview_settings["Request for Quotation"] || {};
(function (settings) {
    settings.add_fields = [...new Set([...(settings.add_fields || []),
        "custom_unread_emails", "custom_emails_today", "custom_last_email_received",
        "custom_ipsol_supplier_total", "custom_ipsol_responded_suppliers",
        "custom_ipsol_reply_emails", "custom_ipsol_cst_due", "custom_ipsol_cst_status"])];
    settings.formatters = settings.formatters || {};
    const previousUnread = settings.formatters.custom_unread_emails;
    settings.formatters.custom_unread_emails = (value, df, doc) => {
        if (previousUnread) return previousUnread(value, df, doc);
        const count = Math.max(0, Number(value || 0));
        return count ? `<span class="ipsol-unread">${count} unread</span>` : "0";
    };
    const originalOnload = settings.onload;
    settings.onload = function (list) {
        list.method = "ipsol_comms.services.personal_list.get";
        if (originalOnload) originalOnload.call(this, list);
        list.page.add_inner_button(__("Team Dashboard"), () => window.ipsolComms?.dashboard("Request for Quotation"));
        if (!list.__ipsol_counter_listener && frappe.realtime?.on) {
            list.__ipsol_counter_listener = true;
            let pending = null;
            frappe.realtime.on("ipsol_comms_counter_update", (event) => {
                if (event?.doctype !== "Request for Quotation") return;
                if (pending) clearTimeout(pending);
                pending = setTimeout(() => {
                    pending = null;
                    list.last_args = null;
                    if (list.refresh) list.refresh();
                }, 1500);
            });
        }
    };
    // Do not override get_indicator: standard ERPNext RFQ status is authoritative.
})(frappe.listview_settings["Request for Quotation"]);
