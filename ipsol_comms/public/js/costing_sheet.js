frappe.ui.form.on("Costing Sheet", {
    setup(frm) {
        frm.set_query("source_supplier_quotation", () => ({
            filters: {opportunity: frm.doc.opportunity || "__none__", docstatus: ["<", 2]}
        }));
    },
    source_supplier_quotation(frm) {
        if (!frm.is_new()) frm.save();
    },
    refresh(frm) {
        if (frm.is_new()) return;
        const flag = frm.doc.margin_flag || "";
        const ok = flag.startsWith("OK");
        frm.dashboard.set_headline(
            `<b>Offer total ${format_currency(frm.doc.offer_total, frm.doc.currency)}</b> · ` +
            `cost ${format_currency(frm.doc.total_cost, frm.doc.currency)} · ` +
            `margin ${format_currency(frm.doc.margin_amount, frm.doc.currency)} (${flt(frm.doc.margin_percent, 1)}%) · ` +
            `<span style="color:${ok ? "var(--green-600)" : "var(--red-600)"};font-weight:600">${frappe.utils.escape_html(flag)}</span>`);
        frm.add_custom_button(__("Reload Supplier Offers"), () =>
            frappe.call({method: "ipsol_comms.services.costing.reload_offers", args: {costing_sheet: frm.doc.name},
                         freeze: true, freeze_message: __("Loading offers...")}).then(() => frm.reload_doc()));
        if (frm.doc.quotation) {
            frm.add_custom_button(__("Open Quotation"), () => frappe.set_route("Form", "Quotation", frm.doc.quotation));
        } else {
            frm.add_custom_button(__("Create Quotation"), () => {
                const go = () => frappe.call({method: "ipsol_comms.services.costing.make_quotation",
                    args: {costing_sheet: frm.doc.name}, freeze: true, freeze_message: __("Creating quotation...")})
                    .then(r => r.message && frappe.set_route("Form", "Quotation", r.message));
                frm.is_dirty() ? frm.save().then(go) : go();
            }).addClass("btn-primary");
        }
        frm.add_custom_button(__("Open Opportunity"), () => frappe.set_route("Form", "Opportunity", frm.doc.opportunity));
    }
});

frappe.ui.form.on("IPSOL Costing Line", {
    supplier_quotation(frm, cdt, cdn) {
        // A different supplier was chosen: prices are taken from that offer on save.
        frappe.model.set_value(cdt, cdn, "supplier_rate", 0);
    }
});
