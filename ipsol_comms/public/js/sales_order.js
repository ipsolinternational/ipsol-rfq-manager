frappe.ui.form.on("Sales Order", {
    refresh(frm) {
        if (!frm.is_new() && !frm.is_dirty() && window.ipsolComms?.renderCaseConversation)
            window.ipsolComms.renderCaseConversation(frm);
        if (frm.doc.docstatus !== 1) return;
        if (frm.doc.custom_pi_no && window.ipsolComms?.sendProforma)
            frm.add_custom_button(__("Send Proforma Invoice"), () => window.ipsolComms.sendProforma(frm))
                .addClass("btn-primary");
        frm.add_custom_button(__("Purchase Orders from Costing"), () =>
            frappe.call({method: "ipsol_comms.services.orders.make_purchase_orders",
                         args: {sales_order: frm.doc.name}, freeze: true,
                         freeze_message: __("Creating purchase orders...")})
                .then(r => {
                    const names = r.message || [];
                    if (names.length === 1) frappe.set_route("Form", "Purchase Order", names[0]);
                    else if (names.length) {
                        frappe.msgprint(__("Draft purchase orders created: {0}", [names.join(", ")]));
                        frappe.set_route("List", "Purchase Order", {name: ["in", names]});
                    }
                }), __("Create"));
        if (!frm.doc.custom_letter_of_credit && ["LC at Sight", "LC Usance"].includes(frm.doc.custom_payment_method)) {
            frm.add_custom_button(__("Letter of Credit"), () => frappe.new_doc("Letter of Credit", {
                sales_order: frm.doc.name, customer: frm.doc.customer, company: frm.doc.company,
                currency: frm.doc.currency, lc_amount: frm.doc.grand_total, incoterm: frm.doc.incoterm,
                named_place: frm.doc.named_place, port_of_loading: frm.doc.custom_port_of_loading,
                port_of_discharge: frm.doc.custom_port_of_discharge,
                tenor: frm.doc.custom_payment_method === "LC Usance" ? "Usance" : "At Sight"}), __("Create"));
        } else if (frm.doc.custom_letter_of_credit) {
            frm.add_custom_button(__("Open Letter of Credit"), () =>
                frappe.set_route("Form", "Letter of Credit", frm.doc.custom_letter_of_credit));
        }
    }
});
