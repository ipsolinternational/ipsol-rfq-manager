frappe.ui.form.on("Landed Cost Sheet", {
    setup(frm) {
        frm.set_query("opportunity", () => ({filters: {company: frm.doc.company || "IPSOL INTERNATIONAL (PRIVATE) LIMITED"}}));
        frm.set_query("source_costing_sheet", () => ({filters: {company: ["like", "NIKEON%"]}}));
    },
    refresh(frm) {
        if (frm.is_new()) return;
        const ok = (frm.doc.margin_status || "").startsWith("OK");
        const pkr = (v) => format_currency(v, "PKR");
        frm.dashboard.set_headline(
            `<b>Total excl. GST ${pkr(frm.doc.selling_total)}</b> · GST ${pkr(frm.doc.gst)} · ` +
            `<b>Total incl. GST ${pkr(frm.doc.total_with_gst)}</b><br>` +
            `Landed cost ${pkr(frm.doc.landed_cost)} · margin ${pkr(frm.doc.margin_amount)} · ` +
            `cash needed at the port ${pkr(frm.doc.cash_at_port)} · rate used ${flt(frm.doc.effective_rate, 2)} · ` +
            `<span style="color:${ok ? "var(--green-600)" : "var(--red-600)"};font-weight:600">` +
            `${frappe.utils.escape_html(frm.doc.margin_status || "")}</span>`);
        frm.add_custom_button(__("Apply Charges Template"), () => {
            frappe.prompt({fieldtype: "Link", fieldname: "template", label: __("Template"), options: "Landed Cost Template",
                           reqd: 1, default: frm.doc.template},
                (v) => frappe.call({method: "ipsol_comms.services.landed_cost.apply_template",
                    args: {sheet: frm.doc.name, template: v.template}, freeze: true}).then(() => frm.reload_doc()),
                __("Local charges template"), __("Apply"));
        });
        if (frm.doc.quotation) {
            frm.add_custom_button(__("Open Quotation"), () => frappe.set_route("Form", "Quotation", frm.doc.quotation));
        } else {
            frm.add_custom_button(__("Make PKR Quotation"), () => {
                const go = () => frappe.call({method: "ipsol_comms.services.landed_cost.make_quotation",
                    args: {sheet: frm.doc.name}, freeze: true, freeze_message: __("Creating quotation...")})
                    .then(r => r.message && frappe.set_route("Form", "Quotation", r.message));
                frm.is_dirty() ? frm.save().then(go) : go();
            }).addClass("btn-primary");
        }
        if (frm.doc.case_no) {
            frm.add_custom_button(__("Refresh Actuals"), () => frappe.call({method: "ipsol_comms.services.landed_cost.refresh_actuals",
                args: {sheet: frm.doc.name}}).then(() => frm.reload_doc()));
        }
        if (frm.doc.source_costing_sheet && !frm.doc.quotation) {
            frm.add_custom_button(__("Update prices from NIKEON costing"), () =>
                frappe.call({method: "ipsol_comms.services.landed_cost.update_from_costing", args: {sheet: frm.doc.name},
                             freeze: true}).then(r => { frappe.show_alert({message: __("{0} line(s) updated", [r.message || 0]), indicator: "green"}); frm.reload_doc(); }));
        }
        if (frm.doc.source_costing_sheet) {
            frm.add_custom_button(__("NIKEON Costing"), () => frappe.set_route("Form", "Costing Sheet", frm.doc.source_costing_sheet));
        }
    },
});

frappe.ui.form.on("Landed Cost Line", {
    pct_code(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (!row.pct_code) return;
        frappe.db.get_doc("PCT Code", row.pct_code).then(p => {
            frappe.model.set_value(cdt, cdn, {customs_duty: p.customs_duty, acd_from_slab: p.acd_from_slab,
                additional_customs_duty: p.additional_customs_duty, regulatory_duty: p.regulatory_duty,
                federal_excise_duty: p.federal_excise_duty, sales_tax: p.sales_tax,
                income_tax_part: p.income_tax_part || "III", rate_note: ""});
        });
    },
    item_code(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (!row.item_code) return;
        frappe.db.get_value("Item", row.item_code, ["stock_uom", "description", "custom_pct_code"]).then(r => {
            const i = r.message || {};
            if (!row.uom) frappe.model.set_value(cdt, cdn, "uom", i.stock_uom);
            if (!row.description) frappe.model.set_value(cdt, cdn, "description", i.description);
            if (!row.pct_code && i.custom_pct_code) frappe.model.set_value(cdt, cdn, "pct_code", i.custom_pct_code);
        });
    },
});
