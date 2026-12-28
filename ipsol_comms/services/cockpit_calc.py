"""Pure stage logic for the Case Cockpit (no frappe imports, unit-tested)."""

TABS = {"conv": "custom_customer_conversation", "rfq": "custom_rfq_supplier_conversation",
        "cmp": "custom_comparison_costing", "ord": "custom_orders_payments",
        "log": "custom_logistics_tab", "acc": "custom_accounts_tab"}


def stages(case_type, f):
    """Pure: ordered stage list from facts. Each stage: key, label, state (done/now/todo/na), hint, tab."""
    def st(key, label, done, hint, tab, na=False):
        return {"key": key, "label": label, "done": bool(done), "na": bool(na), "hint": hint, "tab": TABS.get(tab)}
    common = [
        st("items", "Inquiry & items mapped", f.get("items") and f.get("customer"), "Map the customer and add the items.", "conv"),
        st("rfq", "RFQ sent to suppliers" if case_type != "Indent" else "RFQ sent to principal",
           f.get("rfqs_sent"), "Raise and submit the RFQ.", "rfq"),
        st("offers", "Supplier offers received", f.get("offers"), "Chase pending suppliers (reminders).", "rfq"),
        st("tech", "Technically acceptable offer", f.get("acceptable"), "Mark offers Acceptable / Not Acceptable.", "cmp"),
    ]
    if case_type == "Indent":
        flow = [
            st("quote", "Offer submitted to customer", f.get("quotation_submitted"), "Submit the principal's offer to the customer.", "cmp"),
            st("po", "Customer PO placed with principal", f.get("indent_orders"), "Make the Indent Order when the PO is placed.", "ord"),
            st("ship", "Principal shipped", f.get("indent_shipped"), "Track the principal's shipment and documents.", "log"),
            st("custpaid", "Customer paid principal", f.get("indent_customer_paid"), "Ask the principal to confirm the customer's payment.", "ord"),
            st("commission_inv", "Commission invoice to principal", f.get("commission_invoiced"), "Make and submit the commission invoice.", "ord"),
            st("commission_rcv", "Commission received", f.get("commission_received"), "Record the commission receipt (with tax withheld).", "ord"),
        ]
    else:
        flow = [
            st("costing", "Costing ready", f.get("costing"), "Make the costing from the selected offers.", "cmp"),
            st("quote", "Quotation submitted", f.get("quotation_submitted"), "Review, approve and submit the draft quotation.", "cmp"),
            st("so", "Customer PO → Sales Order", f.get("so_submitted"), "Customer PO received: make the Sales Order.", "ord"),
            st("po", "Supplier POs placed", f.get("po_submitted"), "Make the supplier POs from the costing.", "ord"),
        ] + ([
            # IPSOL local sale: delivered in Pakistan by own vehicle / transporter / courier
            st("dn", "Delivery Note issued", f.get("dn"), "Make the Delivery Note from the Sales Order, print, sign & stamp.", "ord"),
            st("grn", "Customer signed DN / GRN received", f.get("dn_received"),
               "Attach the customer's signed & stamped DN (needed to bill and get paid).", "ord"),
        ] if f.get("local") else [
            st("freight", "Freight forwarder hired", f.get("forwarder"), "Get freight quotes and hire a forwarder.", "log",
               na=f.get("no_freight")),
            st("ship", "Shipped", f.get("shipped"), "Ship and complete the shipping documents.", "log"),
            st("docs", "Shipping documents complete", f.get("docs_complete"), "Upload the missing documents.", "log"),
        ]) + [
            st("invoice", "Customer invoiced", f.get("invoiced"), "Make the customer invoice.", "ord"),
            st("received", "Customer payment received", f.get("received"), "Follow up the customer payment (cheque / TT / LC / CAD - whatever the terms).", "ord"),
            st("paid", "Suppliers paid", f.get("suppliers_paid"), "Pay the suppliers as per their payment terms.", "ord"),
        ]
    out, current = common + flow, None
    for s in out:
        if s["na"]:
            s["state"] = "na"
        elif s["done"]:
            s["state"] = "done"
        elif current is None:
            s["state"], current = "now", s
        else:
            s["state"] = "todo"
    done = sum(1 for s in out if s["state"] in ("done", "na"))
    return {"stages": out, "next": current, "progress": round(done * 100 / len(out)) if out else 0,
            "ready_to_close": current is None}
