frappe.ui.form.on("Quotation", {
    onload(frm) {
        if (frm.is_new() && frm.doc.company) ipsolQuoteDefaults(frm);
    },
    company(frm) {
        if (frm.doc.docstatus === 0) ipsolQuoteDefaults(frm);
    },
    setup(frm) {
        frm.set_query("custom_source_supplier_quotation", () => ({
            filters: {opportunity: frm.doc.opportunity || "__none__", docstatus: ["<", 2]}
        }));
    },
    custom_source_supplier_quotation(frm) {
        // prices + margin are taken from the costing sheet when saved
        if (!frm.is_new() && frm.doc.docstatus === 0 && frm.doc.custom_costing_sheet) {
            frm.save().then(() => frappe.show_alert({indicator: "green",
                message: __("Prices updated from {0} with the costing margin",
                            [frm.doc.custom_source_supplier || frm.doc.custom_source_supplier_quotation || __("the costing")])}));
        }
    },
    refresh(frm) {
        if (!frm.is_new() && !frm.is_dirty() && window.ipsolComms?.renderCaseConversation)
            window.ipsolComms.renderCaseConversation(frm);
        if (frm.doc.docstatus === 1 && window.ipsolComms?.sendDocument) {
            frm.add_custom_button(__("Send Offer to Customer"), async () => {
                window.ipsolComms.sendDocument(frm);
            }).addClass("btn-primary");
        }
        if (frm.doc.custom_landed_cost_sheet) {
            frm.add_custom_button(__("View Landed Cost"), () => frappe.set_route("Form", "Landed Cost Sheet", frm.doc.custom_landed_cost_sheet));
            if (frm.doc.workflow_state === "Pending Approval") {
                frappe.db.get_value("Landed Cost Sheet", frm.doc.custom_landed_cost_sheet, ["margin_status", "landed_cost", "margin_percent"]).then(r => {
                    const v = r.message || {};
                    frm.dashboard.set_headline(__("Waiting for Ahmad Ali's approval. Landed cost {0} · margin {1}% · {2}",
                        [format_currency(v.landed_cost, "PKR"), flt(v.margin_percent, 1), frappe.utils.escape_html(v.margin_status || "")]));
                });
            }
        }
        if (frm.doc.custom_costing_sheet) {
            frm.add_custom_button(__("View Costing"), () => frappe.set_route("Form", "Costing Sheet", frm.doc.custom_costing_sheet));
        } else if (!frm.doc.custom_landed_cost_sheet && frm.doc.opportunity && frm.doc.docstatus === 0 && !frm.is_new()) {
            frm.add_custom_button(__("Create Costing"), () =>
                frappe.call({method: "ipsol_comms.services.costing.make_costing_sheet",
                             args: {opportunity: frm.doc.opportunity}, freeze: true})
                    .then(r => r.message && frappe.set_route("Form", "Costing Sheet", r.message)));
        }
        if (frm.doc.workflow_state === "Pending Approval" && frm.doc.custom_costing_sheet) {
            frappe.db.get_value("Costing Sheet", frm.doc.custom_costing_sheet, ["margin_flag", "margin_percent"]).then(r => {
                const v = r.message || {};
                frm.dashboard.set_headline(__("Waiting for Ahmad Ali's approval. Costing margin {0}% · {1}",
                    [flt(v.margin_percent, 1), frappe.utils.escape_html(v.margin_flag || "")]));
            });
        }
    }
});

function ipsolQuoteDefaults(frm) {
    frappe.call({method: "ipsol_comms.services.quotation.term_defaults", args: {company: frm.doc.company}})
        .then(r => Object.entries(r.message || {}).forEach(([field, value]) => {
            if (!frm.doc[field]) frm.set_value(field, value);
        }));
}
