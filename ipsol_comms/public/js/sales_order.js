frappe.ui.form.on("Sales Order", {
    refresh(frm) {
        if (!frm.is_new() && !frm.is_dirty() && window.ipsolComms?.renderCaseConversation)
            window.ipsolComms.renderCaseConversation(frm);
        if (frm.doc.docstatus !== 1) return;
        if (frm.doc.per_billed < 100)
            frm.add_custom_button(__("Link Existing Invoice"), () =>
                frappe.call({method: "ipsol_comms.services.invoice_link.invoice_candidates",
                             args: {sales_order: frm.doc.name}}).then(r => {
                    const invs = r.message || [];
                    if (!invs.length)
                        return frappe.msgprint(__("No unlinked submitted invoice for this customer."));
                    const d = new frappe.ui.Dialog({
                        title: __("Link an existing invoice to {0}", [frm.doc.name]),
                        fields: [{fieldname: "invoice", fieldtype: "Select", label: __("Sales Invoice"), reqd: 1,
                                  options: invs.map(i => ({value: i.name, label: `${i.name} - ${i.posting_date} - ` +
                                      `${i.currency} ${format_number(i.grand_total)}`})), default: invs[0].name}],
                        primary_action_label: __("Link"),
                        primary_action(v) {
                            d.hide();
                            frappe.call({method: "ipsol_comms.services.invoice_link.link_invoice_to_order",
                                         args: {sales_invoice: v.invoice, sales_order: frm.doc.name},
                                         freeze: true, freeze_message: __("Linking...")})
                                .then(res => {
                                    frappe.show_alert({message: res.message.message, indicator: "green"}, 10);
                                    frm.reload_doc();
                                });
                        },
                    });
                    d.show();
                }), __("IPSOL"));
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
        frm.add_custom_button(__("Shipment File"), () =>
            frappe.call({method: "ipsol_comms.services.shipping.make_shipment_file",
                         args: {sales_order: frm.doc.name}, freeze: true,
                         freeze_message: __("Preparing shipment...")})
                .then(r => r.message && frappe.set_route("Form", "Shipment File", r.message)), __("Create"));
        const method = frm.doc.custom_payment_method || "";
        if (/LC|CAD|Advance/.test(method)) {
            const linked = frm.doc.custom_letter_of_credit || frm.doc.custom_cad_collection || frm.doc.custom_advance_payment;
            const label = /LC/.test(method) ? "Letter of Credit" : /CAD/.test(method) ? "CAD Collection" : "Advance Payment";
            frm.add_custom_button(linked ? __("Open {0}", [__(label)]) : __(label), () =>
                frappe.call({method: "ipsol_comms.services.payment_docs.make_payment_document",
                             args: {sales_order: frm.doc.name}, freeze: true}).then(r => {
                    const res = r.message || {};
                    if (res.name) frappe.set_route("Form", res.doctype, res.name);
                    else frappe.new_doc("Letter of Credit", {
                        sales_order: frm.doc.name, customer: frm.doc.customer, company: frm.doc.company,
                        currency: frm.doc.currency, lc_amount: frm.doc.grand_total, incoterm: frm.doc.incoterm,
                        named_place: frm.doc.named_place, port_of_loading: frm.doc.custom_port_of_loading,
                        port_of_discharge: frm.doc.custom_port_of_discharge,
                        consignee: frm.doc.custom_consignee, notify_party: frm.doc.custom_notify_party,
                        tenor: method === "LC Usance" ? "Usance" : "At Sight"});
                }), linked ? null : __("Create"));
        }
    }
});
