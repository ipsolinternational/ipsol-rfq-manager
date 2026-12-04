"""Idempotent schema for the sales, shipment and intercompany workspaces.

These are Custom DocTypes so existing sites can install them without developer
mode. Validation is registered in hooks, not in an absent generated controller.
"""
import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def field(name, label, typ="Data", **kwargs):
    return dict(fieldname=name, label=label, fieldtype=typ, **kwargs)


def _permissions(roles):
    return [dict(role=role, read=1, write=1, create=1, report=1, export=1,
                 print=0, email=0, share=0, delete=0) for role in roles]


def ensure_doctype(name, fields, roles=(), child=False):
    """Update app-owned definitions without dropping data or site permissions."""
    if frappe.db.exists("DocType", name):
        doc = frappe.get_doc("DocType", name)
        existing = {f.fieldname: f for f in doc.fields}
        for spec in fields:
            if spec["fieldname"] in existing:
                existing[spec["fieldname"]].update(spec)
            else:
                doc.append("fields", spec)
        if not child:
            doc.track_changes = 1
        doc.save(ignore_permissions=True)
    else:
        frappe.get_doc(dict(
            doctype="DocType", name=name, module="IPSOL RFQ Manager", custom=1,
            autoname="hash", istable=int(child), editable_grid=int(child),
            track_changes=int(not child), fields=fields,
            permissions=[] if child else _permissions(roles),
        )).insert(ignore_permissions=True)


def ensure_schema():
    if not frappe.db.exists("Role", "IPSOL Costing Manager"):
        frappe.get_doc({"doctype": "Role", "role_name": "IPSOL Costing Manager", "desk_access": 1}).insert(ignore_permissions=True)
    ensure_doctype("IPSOL Sales Activity", [
        field("company", "Company", "Link", options="Company", reqd=1, in_list_view=1),
        field("reference_doctype", "Document Type", "Link", options="DocType", reqd=1),
        field("reference_name", "Document", "Dynamic Link", options="reference_doctype", reqd=1),
        field("opportunity", "Opportunity", "Link", options="Opportunity", read_only=1),
        field("quotation", "Customer Quotation", "Link", options="Quotation"),
        field("party_type", "Party Type", "Select", options="\nCustomer\nLead\nSupplier"),
        field("party", "Party", "Dynamic Link", options="party_type"),
        field("activity_type", "Activity", "Select", reqd=1, in_list_view=1,
              options="Acknowledgement\nTechnical Clarification\nSupplier Negotiation\nCustomer Negotiation\nFollow Up\nCustomer Target\nCompetitor Offer\nOffer Submission\nAcceptance\nLost Reason\nSupplier Revision"),
        field("status", "Status", "Select", reqd=1, default="Open", in_list_view=1,
              options="Open\nCompleted\nCancelled"),
        field("assigned_to", "Assigned To", "Link", options="User", reqd=1),
        field("due_date", "Due Date", "Date", in_list_view=1),
        field("completed_on", "Completed On", "Datetime", read_only=1),
        field("subject", "Subject", reqd=1, in_list_view=1),
        field("description", "Discussion / Action", "Text Editor"),
        field("currency", "Currency", "Link", options="Currency"),
        field("target_price", "Customer Target Price", "Currency", options="currency"),
        field("competitor", "Competitor"),
        field("competitor_price", "Competitor Price", "Currency", options="currency"),
        field("negotiated_price", "Negotiated Price", "Currency", options="currency"),
        field("reason", "Outcome / Lost Reason", "Small Text"),
        field("attachment", "Supporting Document", "Attach"),
        field("reminder_todo", "Reminder Task", "Link", options="ToDo", read_only=1, hidden=1),
    ], ("System Manager", "Sales Manager", "Sales User", "Purchase Manager", "Purchase User"))

    ensure_doctype("IPSOL Shipment Item", [
        field("purchase_order_item", "Purchase Order Item", "Data", in_list_view=1),
        field("sales_order_item", "Sales Order Item", "Data", in_list_view=1),
        field("item_code", "Item", "Link", options="Item", reqd=1, in_list_view=1),
        field("description", "Description", "Small Text"),
        field("stock_uom", "Stock UOM", "Link", options="UOM", reqd=1),
        field("qty", "Shipment Quantity (Stock UOM)", "Float", reqd=1, in_list_view=1),
        field("received_qty", "Accepted Quantity (Stock UOM)", "Float", in_list_view=1),
        field("rejected_qty", "Rejected Quantity (Stock UOM)", "Float"),
        field("inspection_notes", "Inspection Notes", "Small Text"),
    ], child=True)

    ensure_doctype("IPSOL Shipment Document", [
        field("document_type", "Document Type", "Select", reqd=1, in_list_view=1,
              options="MTC / Test Certificate\nInspection Report\nCommercial Invoice\nPacking List\nBill of Lading\nAir Waybill\nCertificate of Origin\nInsurance\nCustoms Document\nOther"),
        field("document_number", "Document Number", in_list_view=1),
        field("attachment", "Attachment", "Attach", reqd=1, in_list_view=1),
        field("expiry_date", "Expiry Date", "Date"),
        field("notes", "Notes", "Small Text"),
    ], child=True)

    ensure_doctype("IPSOL Shipment", [
        field("company", "Company", "Link", options="Company", reqd=1, in_list_view=1),
        field("opportunity", "Opportunity", "Link", options="Opportunity", read_only=1),
        field("sales_order", "Sales Order", "Link", options="Sales Order"),
        field("purchase_order", "Purchase Order", "Link", options="Purchase Order"),
        field("supplier", "Supplier", "Link", options="Supplier", read_only=1),
        field("customer", "Customer", "Link", options="Customer", read_only=1),
        field("status", "Stage", "Select", default="Planned", reqd=1, in_list_view=1,
              options="Planned\nManufacturing\nReady for Inspection\nInspection Passed\nReady to Ship\nBooked\nIn Transit\nCustoms Clearance\nDelivered\nCancelled"),
        field("assigned_to", "Coordinator", "Link", options="User"),
        field("manufacturing_due", "Manufacturing Due", "Date"),
        field("manufacturing_completed", "Manufacturing Completed", "Date"),
        field("inspection_status", "Inspection Status", "Select", default="Pending",
              options="Pending\nPassed\nFailed\nWaived"),
        field("inspection_date", "Inspection Date", "Date"),
        field("inspection_agency", "Inspection Agency"),
        field("inspection_notes", "Inspection / Waiver Reason", "Small Text"),
        field("items", "Shipment Items", "Table", options="IPSOL Shipment Item", reqd=1),
        field("logistics_section", "Shipping and Customs", "Section Break"),
        field("transport_mode", "Transport Mode", "Select", options="\nSea\nAir\nRoad\nRail\nCourier"),
        field("carrier", "Carrier / Forwarder"),
        field("booking_reference", "Booking Reference"),
        field("tracking_url", "Carrier Tracking URL", "Data", options="URL"),
        field("bill_of_lading", "Bill of Lading"),
        field("air_waybill", "Air Waybill"),
        field("container_number", "Container Number"),
        field("etd", "Estimated Departure", "Date"),
        field("actual_departure", "Actual Departure", "Date"),
        field("eta", "Estimated Arrival", "Date"),
        field("arrival_date", "Actual Arrival", "Date"),
        field("clearance_date", "Customs Cleared", "Date"),
        field("expected_delivery", "Contract Delivery Deadline", "Date", in_list_view=1),
        field("actual_delivery", "Actual Delivery", "Date", in_list_view=1),
        field("storage_free_until", "Storage Free Until", "Date"),
        field("currency", "Cost Currency", "Link", options="Currency", reqd=1),
        field("demurrage_per_day", "Storage / Demurrage Per Day", "Currency", options="currency"),
        field("penalty_per_day", "Agreed Delay Penalty Per Day", "Currency", options="currency"),
        field("penalty_cap", "Agreed Penalty Cap (0 = No Cap)", "Currency", options="currency"),
        field("demurrage_estimate", "Estimated Demurrage", "Currency", options="currency", read_only=1),
        field("penalty_estimate", "Estimated Delay Penalty", "Currency", options="currency", read_only=1),
        field("actual_logistics_cost", "Actual Logistics Cost", "Currency", options="currency"),
        field("actual_cost_notes", "Actual Cost Basis", "Small Text"),
        field("documents", "Shipping and Quality Documents", "Table", options="IPSOL Shipment Document"),
        field("notes", "Notes", "Small Text"),
    ], ("System Manager", "Purchase Manager", "Stock Manager", "Purchase User"))

    ensure_doctype("IPSOL Intercompany Deal", [
        field("selling_company", "Selling Company", "Link", options="Company", reqd=1, in_list_view=1),
        field("buying_company", "Buying Company", "Link", options="Company", reqd=1, in_list_view=1),
        field("internal_customer", "Internal Customer of Selling Company", "Link", options="Customer", reqd=1),
        field("internal_supplier", "Internal Supplier of Buying Company", "Link", options="Supplier", reqd=1),
        field("source_quotation", "Selling Company Quotation", "Link", options="Quotation", reqd=1),
        field("opportunity", "Selling Opportunity", "Link", options="Opportunity", read_only=1),
        field("customer_quotation", "Buying Company End Customer Quotation", "Link", options="Quotation"),
        field("sales_order", "Selling Company Sales Order", "Link", options="Sales Order", read_only=1),
        field("purchase_order", "Buying Company Purchase Order", "Link", options="Purchase Order", read_only=1),
        field("status", "Status", "Select", default="Draft", reqd=1, in_list_view=1,
              options="Draft\nOrders Prepared\nIn Progress\nCompleted\nCancelled"),
        field("buying_currency", "Buying Reporting Currency", "Link", options="Currency", reqd=1),
        field("transfer_exchange_rate", "Selling to Buying Reporting Currency Rate", "Float", reqd=1),
        field("exchange_rate_date", "Reporting Exchange Rate Date", "Date", reqd=1, default="Today"),
        field("selling_currency", "Selling Currency", "Link", options="Currency", read_only=1),
        field("transfer_total", "Transfer Total in Selling Currency", "Currency", options="selling_currency", read_only=1),
        field("buying_transfer_total", "Transfer Total in Buying Currency", "Currency", options="buying_currency", read_only=1),
        field("buying_landed_expenses", "Buying Company Landed Expenses", "Currency", options="buying_currency"),
        field("selling_purchase_cost", "Selling Company Purchase Cost", "Currency", options="selling_currency"),
        field("selling_expenses", "Selling Company Other Expenses", "Currency", options="selling_currency"),
        field("costs_confirmed", "Cost Inputs Reviewed", "Check", default=0),
        field("selling_estimated_profit", "Selling Company Estimated Profit", "Currency", options="selling_currency", read_only=1, depends_on="eval:doc.costs_confirmed"),
        field("buying_estimated_profit", "Buying Company Estimated Profit", "Currency", options="buying_currency", read_only=1, depends_on="eval:doc.costs_confirmed && doc.customer_quotation"),
        field("notes", "Commercial / Cost Basis", "Small Text"),
    ], ("System Manager", "IPSOL Costing Manager"))

    custom = {}
    for dt in ("Opportunity", "Quotation"):
        custom[dt] = [
            field("ipsol_sales_section", "Sales Management", "Section Break"),
            field("ipsol_next_follow_up", "Next Follow Up", "Date"),
            field("ipsol_sales_owner", "Sales Owner", "Link", options="User"),
            field("ipsol_customer_target", "Customer Target Total", "Currency", options="currency", print_hide=1),
            field("ipsol_offer_stage", "Offer Stage", "Select", print_hide=1,
                  options="\nPreparing\nInternally Submitted\nSent to Customer\nNegotiating\nAccepted\nLost\nExpired"),
        ]
    custom["Quotation"] += [
        field("ipsol_revision_of", "Revision Of", "Link", options="Quotation", read_only=1, print_hide=1),
        field("ipsol_revision_reason", "Revision Reason", "Small Text", print_hide=1),
    ]
    for dt in ("Sales Order", "Purchase Order"):
        custom[dt] = [field("ipsol_intercompany_deal", "Intercompany Deal", "Link",
                            options="IPSOL Intercompany Deal", read_only=1, print_hide=1)]
    custom["ToDo"] = [field("ipsol_action_key", "IPSOL Automation Key", hidden=1, read_only=1, unique=1)]
    create_custom_fields(custom, update=True)
    ensure_doctype("IPSOL Daily Summary Log", [
        field("send_key", "Delivery Key", reqd=1, unique=1),
        field("recipient", "Recipient", "Link", options="User", reqd=1),
        field("summary_date", "Summary Date", "Date", reqd=1),
        field("state", "State", "Select", options="Queued", default="Queued", read_only=1),
    ], ("System Manager",))
