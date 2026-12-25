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

        // "Unread emails (N)" shows this user's total and filters to those inquiries.
        const unreadButton = list.page.add_inner_button(__("Unread emails"), () => {
            const active = (list.filter_area?.get() || []).some(f => f[1] === "custom_unread_emails");
            if (active) list.filter_area.remove("custom_unread_emails");
            else list.filter_area.add([["Opportunity", "custom_unread_emails", ">", 0]]);
        });
        const updateUnreadButton = async () => {
            try {
                const r = await frappe.call({method: "ipsol_comms.services.personal_list.unread_total",
                    args: {doctype: "Opportunity"}});
                const n = r.message?.emails || 0;
                unreadButton.text(n ? __("Unread emails ({0})", [n]) : __("Unread emails"))
                    .toggleClass("btn-warning", n > 0).toggleClass("btn-default", !n);
            } catch (e) { /* keep the last value */ }
        };

        const onListPage = () => {
            const route = frappe.get_route();
            return route[0] === "List" && route[1] === "Opportunity" && document.visibilityState === "visible";
        };
        let pending = null;
        const refreshCounters = (delay = 1500) => {
            if (pending) clearTimeout(pending);
            pending = setTimeout(() => {
                pending = null;
                updateUnreadButton();
                if (!onListPage()) return;
                list.last_args = null;
                if (list.refresh) list.refresh();
            }, delay);
        };
        if (!list.__ipsol_counter_listener) {
            list.__ipsol_counter_listener = true;
            // Live update when a new email is matched or someone reads an email.
            frappe.realtime?.on?.("ipsol_comms_counter_update", (event) => {
                if (event?.doctype === "Opportunity") refreshCounters();
            });
            // Back-up refresh every minute while the list is on screen, in case a
            // live update was missed (sleep, network change).
            setInterval(() => { if (onListPage()) refreshCounters(0); }, 60000);
            // Coming back to the list (from an Opportunity or another browser tab).
            document.addEventListener("visibilitychange", () => { if (onListPage()) refreshCounters(300); });
            frappe.router?.on?.("change", () => { if (onListPage()) refreshCounters(300); });
        }
        updateUnreadButton();
    };
    // Deliberately NO get_indicator override: native Open/Quotation/Lost/etc.
    // status stays visible and filterable in the standard ERPNext list view.
})(frappe.listview_settings["Opportunity"]);
