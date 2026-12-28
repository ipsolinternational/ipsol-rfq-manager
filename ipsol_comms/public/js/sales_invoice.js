// IPSOL: link a submitted invoice that was made on its own to its Sales Order (and Delivery Note).
(() => {
    const linkDialog = (invoice, preset, after) => {
        frappe.call({method: "ipsol_comms.services.invoice_link.order_candidates", args: {sales_invoice: invoice}})
            .then(r => {
                const orders = r.message || [];
                if (!orders.length && !preset)
                    return frappe.msgprint(__("No open sales order for this customer and company."));
                const options = orders.map(o => ({
                    value: o.name,
                    label: `${o.name} - ${o.transaction_date} - ${o.currency} ${format_number(o.grand_total)}` +
                           ` (billed ${Math.round(o.per_billed)}%, delivered ${Math.round(o.per_delivered)}%)`,
                }));
                const d = new frappe.ui.Dialog({
                    title: __("Link Invoice {0} to Sales Order", [invoice]),
                    fields: [
                        {fieldname: "sales_order", fieldtype: "Select", label: __("Sales Order"), reqd: 1,
                         options, default: preset || (options[0] && options[0].value)},
                        {fieldtype: "HTML", options: `<p class="text-muted small">${__(
                            "Fills the order and delivery note links on the invoice lines, uses the order's item " +
                            "where the invoice has a duplicate item, and takes the order's payment terms and due " +
                            "date if the invoice has none. Amounts, tax and FBR record are not changed.")}</p>`},
                    ],
                    primary_action_label: __("Link"),
                    primary_action(v) {
                        d.hide();
                        frappe.call({method: "ipsol_comms.services.invoice_link.link_invoice_to_order",
                                     args: {sales_invoice: invoice, sales_order: v.sales_order},
                                     freeze: true, freeze_message: __("Linking...")})
                            .then(res => {
                                frappe.show_alert({message: res.message.message, indicator: "green"}, 10);
                                after && after();
                            });
                    },
                });
                d.show();
            });
    };
    window.ipsolComms = window.ipsolComms || {};
    window.ipsolComms.linkInvoiceToOrder = linkDialog;

    frappe.ui.form.on("Sales Invoice", {
        refresh(frm) {
            if (frm.doc.docstatus !== 1 || frm.doc.is_return) return;
            if (!(frm.doc.items || []).some(i => !i.sales_order)) return;
            frm.add_custom_button(__("Link to Sales Order"), () => linkDialog(frm.doc.name, null, () => frm.reload_doc()),
                                  __("IPSOL"));
        },
    });
})();
