frappe.ui.form.on("Shipment File", {
    refresh(frm) {
        if (frm.is_new()) return;
        if (!frm.is_dirty() && window.ipsolComms?.renderCaseConversation) window.ipsolComms.renderCaseConversation(frm);
        const print = format => frappe.utils.print("Shipment File", frm.doc.name, format, null, null, null);
        frm.add_custom_button(__("Packing List"), () => print("IPSOL Packing List"), __("Print"));
        frm.add_custom_button(frm.doc.mode === "Air" ? __("Draft AWB Instruction") : __("Draft BL Instruction"),
            () => print(frm.doc.mode === "Air" ? "IPSOL Draft AWB Instruction" : "IPSOL Draft BL Instruction"), __("Print"));
        if (frm.doc.sales_invoice) {
            frm.add_custom_button(__("Open Commercial Invoice"), () => frappe.set_route("Form", "Sales Invoice", frm.doc.sales_invoice));
        } else if (frm.doc.sales_order) {
            frm.add_custom_button(__("Create Commercial Invoice"), () =>
                frappe.call({method: "ipsol_comms.services.shipping.make_commercial_invoice",
                             args: {shipment_file: frm.doc.name}, freeze: true})
                    .then(r => r.message && frappe.set_route("Form", "Sales Invoice", r.message))).addClass("btn-primary");
        }
        frm.add_custom_button(__("CIPL set (PDF to sign & stamp)"), () =>
            frappe.call({method: "ipsol_comms.services.shipping.cipl_pdf", args: {shipment_file: frm.doc.name}, freeze: true,
                         freeze_message: __("Building CI + PL + BL/AWB draft…")})
                .then(r => { if (r.message) { window.open(r.message.file_url); frm.reload_doc(); } }), __("Print"));
        if (frm.doc.sales_order) frm.add_custom_button(__("Open Sales Order"), () => frappe.set_route("Form", "Sales Order", frm.doc.sales_order));
        if (frm.doc.indent_order) frm.add_custom_button(__("Open Indent Order"), () => frappe.set_route("Form", "Indent Order", frm.doc.indent_order));
        const t = frm.doc;
        frm.dashboard.set_headline(__("{0} packages · net {1} kg · gross {2} kg · {3} m³{4}", [t.total_packages || 0,
            flt(t.total_net_weight, 2), flt(t.total_gross_weight, 2), flt(t.total_cbm, 3),
            t.mode === "Air" ? " · " + __("chargeable {0} kg", [flt(t.chargeable_weight, 2)]) : ""]));
    }
});
