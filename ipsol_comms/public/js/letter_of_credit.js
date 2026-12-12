frappe.ui.form.on("Letter of Credit", {
    refresh(frm) {
        if (frm.is_new()) return;
        if (!frm.is_dirty() && window.ipsolComms?.renderCaseConversation) window.ipsolComms.renderCaseConversation(frm);
        const today = frappe.datetime.get_today();
        const left = d => d ? frappe.datetime.get_day_diff(d, today) : null;
        const ship = left(frm.doc.latest_shipment_date), exp = left(frm.doc.expiry_date);
        const parts = [];
        if (ship !== null) parts.push(__("Latest shipment in {0} day(s)", [ship]));
        if (exp !== null) parts.push(__("expires in {0} day(s)", [exp]));
        if (parts.length) frm.dashboard.set_headline(parts.join(" · "), (ship !== null && ship <= 5) ? "red" : (ship !== null && ship <= 14 ? "orange" : "blue"));
        if (frm.doc.sales_order)
            frm.add_custom_button(__("Open Sales Order"), () => frappe.set_route("Form", "Sales Order", frm.doc.sales_order));
    }
});
