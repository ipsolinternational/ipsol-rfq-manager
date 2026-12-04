(() => {
    const docs = ["Lead", "Opportunity", "Quotation", "Sales Order", "Delivery Note", "Sales Invoice", "Request for Quotation", "Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice"];
    for (const dt of docs) {
        const settings = frappe.listview_settings[dt] = frappe.listview_settings[dt] || {};
        settings.add_fields = [...new Set([...(settings.add_fields || []), "custom_unread_emails", "custom_emails_today", "custom_supplier_unread"])];
        const indicator = (value, color, label) => Number(value) > 0 ? `<span class="indicator-pill ${color}">${Math.floor(Number(value))} ${__(label)}</span>` : "";
        settings.formatters = {...settings.formatters,
            custom_unread_emails: value => indicator(value, "red", "unread"),
            custom_emails_today: value => indicator(value, "blue", "today"),
            custom_supplier_unread: value => indicator(value, "orange", "supplier")
        };
    }
})();
