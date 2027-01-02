"""Additive, idempotent schema setup. Never delete or modify existing fields.

The 2026-12-06 owner CSV has already been audited: Opportunity, RFQ and
Communication conversation/read fields exist. Fields are still checked at
runtime because the production schema can change between export and install.
"""

import frappe

from ipsol_comms.services.history import initialize_history

# Read-only / hidden / list settings for the case fields (applied on creation).
# Every payment method used in trading AND indent cases (customer and supplier side). Existing
# values stay first and unchanged - LC / CAD / Advance documents are made from their names.
PAYMENT_METHODS = ("\n100% Advance (TT)\n100% Advance at Material Readiness\nAdvance + Balance before Shipment"
                   "\nCAD (D/P at Sight)\nLC at Sight\nLC Usance\n30 Days Net\nOpen Account"
                   "\nPartial Advance + Balance against Copy Documents\nTT against Copy Documents\nD/A (Documents against Acceptance)"
                   "\nAdvance + LC\n60 Days Net\n90 Days Net\nBank Guarantee / SBLC\nCheque / Pay Order\nCash\nCheque against Delivery\nCredit as per PO\nOther (see terms)")

CASE_FIELD_PROPS = {
    "custom_ipsol_technical_status": dict(allow_on_submit=1, no_copy=1),
    "custom_ipsol_technical_note": dict(allow_on_submit=1, no_copy=1),
    "custom_ipsol_hold_reminders": dict(allow_on_submit=1),
    "custom_case_no": dict(read_only=1, no_copy=1, in_standard_filter=1, bold=1),
    "custom_case_type": dict(default="Trading", in_standard_filter=1,
                             description="Indent: the principal ships and invoices the customer; we earn a commission."),
    "custom_principal_agreement": dict(collapsible=1),
    "custom_case_status": dict(read_only=1, no_copy=1, in_list_view=1, in_standard_filter=1,
                               default="New Inquiry"),
    "custom_case_status_since": dict(read_only=1, no_copy=1),
    "custom_case_reason": dict(read_only=1, no_copy=1),
    "custom_case_exit": dict(hidden=1, read_only=1, no_copy=1),
    "custom_case_exit_rank": dict(hidden=1, read_only=1, no_copy=1),
    "custom_case_floor": dict(read_only=1, no_copy=1),
    "custom_case_history": dict(read_only=1, no_copy=1),
}


FIELD_SPECS = {
    "Opportunity": [
        ("custom_customer_rfq_number", "Customer RFQ Number", "Data", "", "expected_closing"),
        ("custom_ipsol_creation_email", "Opportunity Creation Email", "Link", "Communication", "custom_customer_rfq_number"),
        ("custom_customer_quotation_deadline", "Customer Quotation Deadline", "Datetime", "", "custom_customer_rfq_number"),
        ("custom_customer_conversation", "Customer Conversation", "Tab Break", "", "custom_customer_quotation_deadline"),
        ("custom_customer_email_threads", "Customer Email Threads", "HTML", "", "custom_customer_conversation"),
        ("custom_emails_today", "Customer Emails Today", "Int", "", "custom_customer_rfq_number"),
        ("custom_unread_emails", "Customer Unread Emails", "Int", "", "custom_emails_today"),
        ("custom_last_email_received", "Last Customer Email Received", "Datetime", "", "custom_unread_emails"),
        ("custom_ipsol_received_via", "Received Via Mailbox", "Link", "Email Account", "company"),
        ("custom_case_no", "Case No.", "Link", "Trade File", "status"),
        ("custom_case_type", "Case Type", "Select", "Trading\nIndent", "custom_case_no"),
        ("custom_case_status", "Case Status", "Select", "New Inquiry\nUnder Review\nUnder RFQ\nQuotations Receiving\nComparison Ready\nAwaiting Approval\nOffer Submitted\nUnder Negotiation\nPO Received (Won)\nPurchase Ordered\nShipped / In Transit\nDelivered\nInvoiced\nClosed - Paid\nLost\nDropped / No Bid\nOn Hold\nOffer Expired", "custom_case_no"),
        ("custom_case_status_since", "Case Status Since", "Datetime", "", "custom_case_status"),
        ("custom_case_reason", "Case Reason / Note", "Small Text", "", "custom_case_status_since"),
        ("custom_case_exit", "Case Exit", "Select", "\nLost\nDropped / No Bid\nOn Hold", "custom_case_reason"),
        ("custom_case_exit_rank", "Case Exit Stage", "Int", "", "custom_case_exit"),
        ("custom_case_floor", "Stage Confirmed From Emails", "Select", "\nUnder Review\nUnder RFQ\nQuotations Receiving\nComparison Ready\nAwaiting Approval\nOffer Submitted\nUnder Negotiation\nPO Received (Won)\nPurchase Ordered\nShipped / In Transit\nDelivered\nInvoiced\nClosed - Paid", "custom_case_exit_rank"),
        ("custom_rfq_supplier_conversation", "RFQ Supplier Conversation", "Tab Break", "", "custom_customer_email_threads"),
        ("custom_rfq_supplier_threads", "RFQ Supplier Threads", "HTML", "", "custom_rfq_supplier_conversation"),
        ("custom_comparison_costing", "Comparison & Costing", "Tab Break", "", "custom_rfq_supplier_threads"),
        ("custom_comparison_view", "Comparison View", "HTML", "", "custom_comparison_costing"),
        ("custom_orders_payments", "Orders & Payments", "Tab Break", "", "custom_comparison_view"),
        ("custom_orders_view", "Orders View", "HTML", "", "custom_orders_payments"),
        ("custom_logistics_tab", "Logistics & Documents", "Tab Break", "", "custom_orders_view"),
        ("custom_logistics_view", "Logistics View", "HTML", "", "custom_logistics_tab"),
        ("custom_accounts_tab", "Accounts & Profit", "Tab Break", "", "custom_logistics_view"),
        ("custom_accounts_view", "Accounts View", "HTML", "", "custom_accounts_tab"),
        ("custom_cockpit_tab", "Case Cockpit", "Tab Break", "", "custom_accounts_view"),
        ("custom_cockpit_view", "Cockpit View", "HTML", "", "custom_cockpit_tab"),
        ("custom_case_history_tab", "Case History", "Tab Break", "", "custom_customer_email_threads"),
        ("custom_case_history", "Case History", "Table", "IPSOL Case Status Log", "custom_case_history_tab"),
    ],
    "Request for Quotation": [
        ("custom_internal_rfq_no", "Internal RFQ No", "Data", "", "transaction_date"),
        ("custom_supplier_conversations", "Supplier Conversations", "Tab Break", "", "items"),
        ("custom_supplier_email_threads", "Supplier Email Threads", "HTML", "", "custom_supplier_conversations"),
        ("custom_emails_today", "Supplier Emails Today", "Int", "", "custom_internal_rfq_no"),
        ("custom_unread_emails", "Supplier Unread Emails", "Int", "", "custom_emails_today"),
        ("custom_last_email_received", "Last Supplier Email Received", "Datetime", "", "custom_unread_emails"),
        ("custom_ipsol_sender_account", "RFQ Outgoing Email Account", "Link", "Email Account", "subject"),
        ("custom_ipsol_supplier_deadline", "Supplier Quotation Deadline", "Date", "", "custom_ipsol_sender_account"),
        ("custom_ipsol_cst_due", "Comparison Sheet Due Date", "Date", "", "custom_ipsol_supplier_deadline"),
        ("custom_ipsol_cst_status", "Comparison Sheet Status", "Select", "Not Started\nAssigned\nIn Progress\nReady for Review\nApproved", "custom_ipsol_cst_due"),
        ("custom_ipsol_supplier_total", "Suppliers Invited", "Int", "", "custom_ipsol_cst_status"),
        ("custom_ipsol_responded_suppliers", "Suppliers Responded", "Int", "", "custom_ipsol_supplier_total"),
        ("custom_ipsol_reply_emails", "Supplier Reply Emails", "Int", "", "custom_ipsol_responded_suppliers"),
    ],
    "Task": [
        ("custom_ipsol_email", "Company Email(s)", "Small Text", "", "subject"),
        ("custom_ipsol_conv_status", "Conversation Status", "Select",
         "Not Contacted\nAwaiting Reply\nReplied\nDocuments Requested\nRegistered\nRejected", "custom_ipsol_email"),
    ],
    "Project": [
        ("custom_ipsol_conv_tab", "Company Conversations", "Tab Break", "", ""),
        ("custom_ipsol_company_threads", "Company Conversation Tiles", "HTML", "", "custom_ipsol_conv_tab"),
    ],
    "Communication": [
        ("company", "Company", "Link", "Company", "reference_name"),
        ("custom_deal_opportunity", "Deal Opportunity", "Link", "Opportunity", "reference_name"),
        ("custom_rfq_supplier", "RFQ Supplier", "Link", "Supplier", "custom_deal_opportunity"),
        ("custom_customer_read", "Customer Read (Legacy Team Flag)", "Check", "", "custom_rfq_supplier"),
        ("custom_rfq_read", "RFQ Read (Legacy Team Flag)", "Check", "", "custom_customer_read"),
    ],
    "Supplier": [
        ("custom_ipsol_secondary_group_1", "Secondary Supplier Group 1", "Link", "Supplier Group", "supplier_group"),
        ("custom_ipsol_secondary_group_2", "Secondary Supplier Group 2", "Link", "Supplier Group", "custom_ipsol_secondary_group_1"),
        ("custom_ipsol_secondary_group_3", "Secondary Supplier Group 3", "Link", "Supplier Group", "custom_ipsol_secondary_group_2"),
        ("custom_ipsol_secondary_group_4", "Secondary Supplier Group 4", "Link", "Supplier Group", "custom_ipsol_secondary_group_3"),
        ("custom_ipsol_secondary_group_5", "Secondary Supplier Group 5", "Link", "Supplier Group", "custom_ipsol_secondary_group_4"),
        ("custom_ipsol_rfq_email", "RFQ Email", "Data", "Email", "custom_ipsol_secondary_group_5"),
        ("custom_ipsol_additional_groups", "Additional Supplier Groups", "Table", "IPSOL Supplier Group Row", "custom_ipsol_rfq_email"),
        ("custom_ipsol_business_classification", "Industrial Business Classification", "Select", "\nManufacturer\nTrader\nStockist\nManufacturer & Trader", "custom_ipsol_additional_groups"),
        ("custom_ipsol_verification", "Supplier Verification", "Select", "Unverified\nVerified\nPreferred\nBlocked", "custom_ipsol_business_classification"),
        ("custom_ipsol_capability_notes", "Product Capability Notes", "Small Text", "", "custom_ipsol_verification"),
        ("custom_ipsol_email_health", "Email Health", "Select", "Unknown\nValid\nPermanent Reject\nNeeds Review", "custom_ipsol_capability_notes"),
        ("custom_ipsol_do_not_contact", "Do Not Contact / Block RFQs", "Check", "", "custom_ipsol_email_health"),
        ("custom_principal_agreement", "Principal Agreement (Indent)", "Section Break", "", "custom_ipsol_do_not_contact"),
        ("custom_is_principal", "We Are Their Agent (Principal)", "Check", "", "custom_principal_agreement"),
        ("custom_default_commission_percent", "Default Commission %", "Percent", "", "custom_is_principal"),
        ("custom_agency_territory", "Agency Territory", "Data", "", "custom_default_commission_percent"),
        ("custom_agency_exclusive", "Exclusive Agency", "Check", "", "custom_agency_territory"),
        ("custom_agency_valid_till", "Agreement Valid Till", "Date", "", "custom_agency_exclusive"),
        ("custom_agency_agreement_file", "Agreement File", "Attach", "", "custom_agency_valid_till"),
        ("custom_agency_notes", "Agreement Notes", "Small Text", "", "custom_agency_agreement_file"),
    ],
    "Email Account": [
        ("company", "Company", "Link", "Company", "email_id"),
    ],
    "Supplier Quotation": [
        ("custom_ipsol_technical_status", "Technical Evaluation", "Select", "\nAcceptable\nAcceptable with Deviation\nClarification Needed\nNot Acceptable", "valid_till"),
        ("custom_ipsol_technical_note", "Technical Evaluation Note", "Small Text", "", "custom_ipsol_technical_status"),
    ],
    "Request for Quotation Supplier": [
        ("custom_ipsol_response_status", "Supplier Response Status", "Select", "Awaiting Reply\nWill Quote\nQuotation Received\nTechnical Clarification\nNo Stock\nNo Quote\nNot Our Product\nInvalid Email\nDiscontinued Product\nDo Not Contact", "quote_status"),
        ("custom_ipsol_hold_reminders", "Hold Automatic Reminders", "Check", "", "custom_ipsol_response_status"),
    ],
}


# Only the small email-count Custom Fields are exposed as list columns. ERPNext's
# standard Status indicator is never changed or replaced.
LIST_COLUMNS = {
    "Opportunity": {"custom_unread_emails", "custom_emails_today", "custom_last_email_received",
                    "custom_customer_quotation_deadline"},
    "Request for Quotation": {"custom_unread_emails", "custom_emails_today",
                             "custom_ipsol_responded_suppliers", "custom_last_email_received", "custom_ipsol_cst_due"},
}


def ensure_fields():
    """Install missing fields and expose agreed email columns; never alter types."""
    for doctype, specs in FIELD_SPECS.items():
        meta = frappe.get_meta(doctype, cached=False)
        for name, label, kind, options, after in specs:
            existing = meta.get_field(name)
            if existing:
                if existing.fieldtype != kind:
                    frappe.throw(
                        f"IPSOL Comms will not overwrite {doctype}.{name}: existing type "
                        f"{existing.fieldtype} differs from required type {kind}."
                    )
                # Only validate options for our fields; legacy field types and
                # options remain untouched. Explicitly requested list visibility
                # is the sole small metadata update to reused fields.
                if name.startswith("custom_ipsol_") and kind in ("Link", "Table") and existing.options != options:
                    frappe.throw(f"IPSOL Comms field {doctype}.{name} has incompatible options")
                if name in LIST_COLUMNS.get(doctype, set()) and not existing.in_list_view:
                    custom = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": name}, "name")
                    if custom:
                        frappe.db.set_value("Custom Field", custom, "in_list_view", 1)
                if CASE_FIELD_PROPS.get(name, {}).get("allow_on_submit") and not existing.allow_on_submit:
                    custom = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": name}, "name")
                    if custom:
                        frappe.db.set_value("Custom Field", custom, "allow_on_submit", 1)
                        frappe.clear_cache(doctype=doctype)
                continue
            data = {
                "doctype": "Custom Field", "dt": doctype, "fieldname": name,
                "label": label, "fieldtype": kind, "insert_after": after if meta.get_field(after) else "",
            }
            data.update(CASE_FIELD_PROPS.get(name, {}))
            if name == "custom_ipsol_creation_email":
                data.update(read_only=1, no_copy=1, hidden=1)
            if name == "custom_ipsol_received_via":
                data.update(read_only=1, no_copy=1)
            if options:
                data["options"] = options
            if name in LIST_COLUMNS.get(doctype, set()):
                data["in_list_view"] = 1
            if name == "custom_ipsol_cst_status":
                data["default"] = "Not Started"
            if name == "custom_ipsol_verification":
                data["default"] = "Unverified"
            if name == "custom_ipsol_email_health":
                data["default"] = "Unknown"
            if name == "custom_ipsol_conv_status":
                data.update(default="Not Contacted", in_list_view=1, in_standard_filter=1)
            frappe.get_doc(data).insert(ignore_permissions=True)
            meta = frappe.get_meta(doctype, cached=False)
        frappe.clear_cache(doctype=doctype)


def ensure_opportunity_mailbox_field():
    """Have ERPNext record the receiving mailbox on emailed Opportunities.

    Frappe's inbound mail sets the DocType's recipient_account_field when it
    creates a new document; services/intake.py reads it to pick the company.
    An administrator's own choice of a different field is left untouched.
    """
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter

    current = frappe.get_meta("Opportunity", cached=False).get("recipient_account_field")
    if current and current != "custom_ipsol_received_via":
        return
    if not current:
        make_property_setter("Opportunity", None, "recipient_account_field",
                             "custom_ipsol_received_via", "Data", for_doctype=True)
        frappe.clear_cache(doctype="Opportunity")


def ensure_unread_filters():
    for doctype in LIST_COLUMNS:
        identity = {"reference_doctype": doctype, "filter_name": "Unread Emails Only",
                    "for_user": ["is", "not set"]}
        if not frappe.db.exists("List Filter", identity):
            frappe.get_doc({"doctype": "List Filter", "reference_doctype": doctype,
                "filter_name": "Unread Emails Only",
                "filters": frappe.as_json([[doctype, "custom_unread_emails", ">", 0]]),
                "sort_field": "custom_last_email_received", "sort_order": "desc"
            }).insert(ignore_permissions=True)


def seed_settings():
    defaults = {
        "rfq_hourly_limit": 120,
        "domain_hourly_limit": 60,
        "reminders_enabled": 1,
        "first_reminder_days": 3,
        "second_reminder_days": 7,
        # Sending stays DISABLED until an administrator validates company mailboxes
        # and performs a real staging test. Installing the app must not send emails.
        "dispatch_enabled": 0,
    }
    for key, value in defaults.items():
        if frappe.db.get_single_value("IPSOL Comms Settings", key) is None:
            frappe.db.set_single_value("IPSOL Comms Settings", key, value)


def enable_company_sharing_once():
    """IPSOL and Nikeon work as one group: share conversations on first install.

    A never-saved Check reads back as 0, so a "None means unset" test cannot
    tell it apart from an administrator's explicit "off". A cache-free flag
    in Default Value records that the one-time default has been applied.
    """
    flag = "ipsol_comms_company_sharing_defaulted"
    if frappe.db.get_default(flag):
        return
    frappe.db.set_single_value("IPSOL Comms Settings", "share_conversations_across_companies", 1)
    frappe.db.set_default(flag, "1")


def after_install():
    ensure_fields()
    enable_company_sharing_once()
    ensure_opportunity_mailbox_field()
    ensure_unread_filters()
    seed_settings()
    initialize_history()
    ensure_case_setup()
    ensure_phase2()
    ensure_phase3()
    ensure_phase4()
    ensure_phase5()
    ensure_outreach()
    ensure_landed_cost()


def ensure_supplier_group_labels():
    """The standard Supplier Group field is the primary product range."""
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter
    if frappe.get_meta("Supplier").get_field("supplier_group").label != "Primary Supplier Group":
        make_property_setter("Supplier", "supplier_group", "label", "Primary Supplier Group", "Data")


def order_rfq_conversation_tab():
    """Tab order on Opportunity: Customer Conversation, RFQ Supplier Conversation,
    Comparison & Costing, Orders & Payments, Case History."""
    name = frappe.db.get_value("Custom Field", {"dt": "Opportunity", "fieldname": "custom_case_history_tab"}, "name")
    if not name:
        return
    last = None
    for field in ("custom_rfq_supplier_threads", "custom_comparison_view", "custom_orders_view", "custom_logistics_view",
                  "custom_accounts_view", "custom_cockpit_view"):
        if frappe.db.exists("Custom Field", {"dt": "Opportunity", "fieldname": field}):
            last = field
    if last and frappe.db.get_value("Custom Field", name, "insert_after") != last:
        frappe.db.set_value("Custom Field", name, "insert_after", last)
        frappe.clear_cache(doctype="Opportunity")


AFTER_MIGRATE_STEPS = ("ensure_fields", "order_rfq_conversation_tab", "ensure_supplier_group_labels",
                       "enable_company_sharing_once", "ensure_opportunity_mailbox_field", "ensure_unread_filters",
                       "seed_settings", "initialize_history", "ensure_case_setup", "ensure_phase2", "ensure_phase3",
                       "ensure_phase4", "ensure_phase5", "ensure_outreach", "ensure_marketing")


def run_setup_steps():
    """Run every setup step on its own: one failing step no longer stops the rest.
    Returns [(step, "ok" | error text)] and logs each failure in Error Log."""
    import traceback
    report = []
    for name in AFTER_MIGRATE_STEPS:
        fn = globals().get(name)
        if not fn:
            continue
        try:
            fn()
            frappe.db.commit()
            report.append((name, "ok"))
        except Exception:
            frappe.db.rollback()
            tb = traceback.format_exc()
            frappe.log_error(title=f"IPSOL Comms setup step {name} failed", message=tb)
            report.append((name, tb[-900:]))
    return report


def after_migrate():
    run_setup_steps()


@frappe.whitelist(methods=["POST"])
def repair_setup():
    """System Manager: re-run the app's setup (fields, tabs, print formats) and see which step fails."""
    frappe.only_for("System Manager")
    return run_setup_steps()


# Accounts the blueprint needs that the existing charts do not have.
# (company abbr, account name, parent group, account type, currency)
TRADE_ACCOUNTS = [
    ("NGT", "Inter-company Sales - IPSOL", "Trading Revenue", "", ""),
    ("NGT", "Inter-company Receivable - IPSOL", "Accounts Receivable", "Receivable", "USD"),
    ("NGT", "Commission Receivable - USD", "Accounts Receivable", "Receivable", "USD"),
    ("NGT", "LC Margin Deposits", "Trade & Logistics Advances", "", ""),
    ("IPSOL", "Inter-company Purchases - NIKEON", "Trading Direct Costs", "", ""),
    ("IPSOL", "Inter-company Payable - NIKEON", "Accounts Payable", "Payable", "USD"),
    ("IPSOL", "Commission Receivable - USD", "Accounts Receivable", "Receivable", "USD"),
    ("IPSOL", "LC Margin Deposits", "Trade & Logistics Advances", "", ""),
]


def ensure_trade_accounts():
    """Add missing ledger accounts; never rename, move or delete any."""
    for abbr, account_name, parent, account_type, currency in TRADE_ACCOUNTS:
        company = frappe.db.get_value("Company", {"abbr": abbr}, "name")
        if not company:
            continue
        if frappe.db.exists("Account", {"account_name": account_name, "company": company}):
            continue
        parent_name = frappe.db.get_value("Account", {"account_name": parent, "company": company,
                                                      "is_group": 1}, "name")
        if not parent_name:
            continue
        doc = frappe.get_doc({"doctype": "Account", "account_name": account_name, "company": company,
                              "parent_account": parent_name, "is_group": 0})
        if account_type:
            doc.account_type = account_type
        if currency:
            doc.account_currency = currency
        try:
            doc.insert(ignore_permissions=True)
        except Exception:
            frappe.log_error(title=f"IPSOL Comms could not add account {account_name} ({abbr})")


def ensure_trade_file_dimension():
    """Profit per case: the case number is an accounting dimension."""
    if frappe.db.exists("Accounting Dimension", {"document_type": "Trade File"}):
        return
    frappe.get_doc({"doctype": "Accounting Dimension", "document_type": "Trade File"}).insert(
        ignore_permissions=True)


def ensure_address_types():
    """Consignee and Notify Party addresses for shipping documents."""
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter

    field = frappe.get_meta("Address", cached=False).get_field("address_type")
    options = [o for o in (field.options or "").split("\n") if o]
    missing = [o for o in ("Consignee", "Notify Party") if o not in options]
    if missing:
        make_property_setter("Address", "address_type", "options", "\n".join(options + missing), "Text")
        frappe.clear_cache(doctype="Address")


def hide_legacy_rfq_progress():
    """The automatic Case Status replaces the manual RFQ Progress field."""
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter

    field = frappe.get_meta("Opportunity", cached=False).get_field("custom_rfq_progress")
    if field and not field.hidden:
        make_property_setter("Opportunity", "custom_rfq_progress", "hidden", 1, "Check")
        make_property_setter("Opportunity", "custom_rfq_progress", "in_list_view", 0, "Check")


def initialize_case_status_once():
    flag = "ipsol_comms_case_status_initialized"
    if frappe.db.get_default(flag):
        return
    frappe.db.set_default(flag, "1")
    frappe.enqueue("ipsol_comms.services.cases.initialize_all", queue="long", timeout=3600,
                   enqueue_after_commit=True)


def assign_case_numbers_once():
    flag = "ipsol_comms_case_numbers_from_opportunity"
    if frappe.db.get_default(flag):
        return
    frappe.db.set_default(flag, "1")
    frappe.enqueue("ipsol_comms.services.cases.assign_all_case_numbers", queue="long", timeout=3600,
                   enqueue_after_commit=True)


def ensure_case_setup():
    for step in (ensure_address_types, hide_legacy_rfq_progress, ensure_trade_accounts,
                 ensure_trade_file_dimension, assign_case_numbers_once, initialize_case_status_once,
                 ensure_opportunity_sort):
        try:
            step()
        except Exception:
            frappe.log_error(title=f"IPSOL Comms setup step {step.__name__} failed")


def ensure_opportunity_sort():
    """Inquiry list newest first by arrival (creation). Sorting by 'Last Updated'
    lets every incoming email push an old inquiry back to the top."""
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter
    for prop, value in (("sort_field", "creation"), ("sort_order", "DESC")):
        if frappe.db.get_value("DocType", "Opportunity", prop) != value or frappe.db.exists(
                "Property Setter", {"doc_type": "Opportunity", "property": prop, "value": ["!=", value]}):
            make_property_setter("Opportunity", None, prop, value, "Data", for_doctype=True,
                                 validate_fields_for_doctype=False)
    # once: drop the sort each user last picked on the Opportunity list, so the
    # new default shows for everyone (their filters and columns are kept)
    if frappe.db.get_default("ipsol_opportunity_sort_reset"):
        return
    import json
    for row in frappe.db.sql("select user, data from `__UserSettings` where doctype='Opportunity'", as_dict=True):
        try:
            data = json.loads(row.data or "{}")
        except ValueError:
            continue
        changed = False
        for view in data.values():
            if isinstance(view, dict):
                for key in ("sort_by", "sort_order"):
                    if key in view:
                        view.pop(key)
                        changed = True
        if changed:
            frappe.db.sql("update `__UserSettings` set data=%s where user=%s and doctype='Opportunity'",
                          (json.dumps(data), row.user))
    frappe.db.set_default("ipsol_opportunity_sort_reset", "1")
    frappe.clear_cache(doctype="Opportunity")


# ----------------------------------------------------------------- Phase 2
APPROVER_ROLE = "Quotation Approver"
APPROVER_USERS = ("ahmad.ali@ipsol-intl.com",)

# (doctype, fieldname, label, type, options, insert_after, extra properties)
PHASE2_FIELDS = [
    ("Quotation", "custom_customer_ref", "Customer Reference (Your Ref.)", "Data", "", "transaction_date", {}),
    ("Quotation", "custom_customer_ref_date", "Customer RFQ Date", "Date", "", "custom_customer_ref", {}),
    ("Quotation", "custom_revision", "Revision", "Int", "", "custom_customer_ref_date",
     {"read_only": 1, "no_copy": 1}),
    ("Quotation", "custom_costing_sheet", "Costing Sheet", "Link", "Costing Sheet", "custom_revision",
     {"no_copy": 1}),
    ("Quotation", "custom_source_supplier_quotation", "Offer On Behalf Of (Source Offer)", "Link",
     "Supplier Quotation", "custom_costing_sheet",
     {"no_copy": 1, "description": "Pick the supplier offer this quotation is based on: prices are taken from "
                                   "it with the costing margin when you save."}),
    ("Quotation", "custom_source_supplier", "Source Supplier", "Link", "Supplier",
     "custom_source_supplier_quotation", {"read_only": 1, "no_copy": 1,
                                          "fetch_from": "custom_source_supplier_quotation.supplier"}),
    ("Sales Order", "custom_source_supplier_quotation", "Source Offer (Supplier Quotation)", "Link",
     "Supplier Quotation", "po_no", {"read_only": 1}),
    ("Sales Order", "custom_source_supplier", "Source Supplier", "Link", "Supplier",
     "custom_source_supplier_quotation", {"read_only": 1}),
    ("Quotation", "custom_shipment_mode", "Shipment Mode", "Select", "\nSea\nAir\nSea or Air\nRoad\nCourier\nLocal Delivery",
     "named_place", {}),
    ("Quotation", "custom_port_of_loading", "Port of Loading", "Data", "", "custom_shipment_mode", {}),
    ("Quotation", "custom_port_of_discharge", "Port of Discharge", "Data", "", "custom_port_of_loading", {}),
    ("Quotation", "custom_freight_amount", "Freight + Docs Charged", "Currency", "currency",
     "custom_port_of_discharge",
     {"description": "Printed as: Ex Works + Freight + Docs = Total."}),
    ("Quotation", "custom_sales_terms_section", "Sales Terms & Conditions", "Section Break", "", "terms",
     {"description": "Filled with the company's defaults; change only what differs. Empty terms are not printed."}),
    ("Quotation", "custom_mtc", "MTC", "Data", "", "custom_sales_terms_section", {}),
    ("Quotation", "custom_marking_packing", "Marking & Packing", "Data", "", "custom_mtc", {}),
    ("Quotation", "custom_payment_method", "Payment Term", "Select",
     PAYMENT_METHODS, "custom_marking_packing",
     {"description": "Printed as the payment terms and carried to the Sales Order (LC / CAD / Advance documents)."}),
    ("Quotation", "custom_validity", "Validity", "Data", "", "custom_payment_method", {}),
    ("Quotation", "custom_payment_terms_text", "Payment Terms (printed)", "Data", "", "custom_validity", {}),
    ("Quotation", "custom_taxes_text", "Taxes", "Data", "", "custom_payment_terms_text", {}),
    ("Quotation", "custom_tolerance", "Tolerance of Dimension", "Data", "", "custom_taxes_text", {}),
    ("Quotation", "custom_terms_col", "", "Column Break", "", "custom_tolerance", {}),
    ("Quotation", "custom_certificates", "Certificates", "Data", "", "custom_terms_col", {}),
    ("Quotation", "custom_packing", "Packing", "Data", "", "custom_certificates", {}),
    ("Quotation", "custom_documentation", "Documentation", "Small Text", "", "custom_packing", {}),
    ("Quotation", "custom_general_conditions", "General Conditions", "Small Text", "", "custom_documentation", {}),
    ("Quotation", "custom_bank_charges", "Bank Charges", "Small Text", "", "custom_general_conditions", {}),
    ("Quotation", "custom_additional_terms", "Additional Terms", "Small Text", "", "custom_bank_charges", {}),
    ("Quotation", "custom_approved_on", "Approved On", "Datetime", "", "custom_additional_terms",
     {"read_only": 1, "no_copy": 1}),
    ("Quotation", "custom_followups_sent", "Follow-ups Sent", "Int", "", "custom_approved_on",
     {"read_only": 1, "no_copy": 1, "hidden": 1}),
    ("Quotation", "custom_customer_conversation", "Customer Conversation", "Tab Break", "", "custom_followups_sent",
     {}),
    ("Quotation", "custom_customer_email_threads", "Customer Email Threads", "HTML", "",
     "custom_customer_conversation", {}),
    ("Quotation Item", "custom_delivery", "Delivery", "Data", "", "qty",
     {"in_list_view": 1, "columns": 1, "description": "e.g. 8 WEEKS"}),
]
# Existing fields reused as printable terms (created by your team earlier).
REUSED_TERM_FIELDS = {"custom_lead_time": "Data", "custom_origin__make": "Data"}


def ensure_phase2_fields():
    for doctype, name, label, kind, options, after, extra in PHASE2_FIELDS:
        meta = frappe.get_meta(doctype, cached=False)
        existing = meta.get_field(name)
        if existing:
            if existing.fieldtype != kind:
                frappe.throw(f"IPSOL Comms will not overwrite {doctype}.{name} ({existing.fieldtype} vs {kind}).")
            custom = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": name})
            if custom and extra.get("description") and existing.description != extra["description"]:
                frappe.db.set_value("Custom Field", custom, "description", extra["description"])
            continue
        data = {"doctype": "Custom Field", "dt": doctype, "fieldname": name, "label": label,
                "fieldtype": kind, "insert_after": after if meta.get_field(after) else ""}
        if options:
            data["options"] = options
        data.update(extra)
        frappe.get_doc(data).insert(ignore_permissions=True)
    for doctype in {d for d, *_ in PHASE2_FIELDS}:
        frappe.clear_cache(doctype=doctype)


def ensure_approver_role():
    """before_migrate: the role must exist before Costing Sheet permissions sync."""
    if not frappe.db.exists("Role", APPROVER_ROLE):
        frappe.get_doc({"doctype": "Role", "role_name": APPROVER_ROLE, "desk_access": 1}).insert(
            ignore_permissions=True)
        frappe.db.commit()


def _grant_role(user, role):
    """A user with a Role Profile gets its roles back on every save, so put the
    role on the profile(s) too."""
    doc = frappe.get_doc("User", user)
    profiles = [r.role_profile for r in (doc.get("role_profiles") or [])]
    if doc.get("role_profile_name"):
        profiles.append(doc.role_profile_name)
    for name in set(profiles):
        if frappe.db.exists("Role Profile", name):
            profile = frappe.get_doc("Role Profile", name)
            if role not in [r.role for r in profile.roles]:
                profile.append("roles", {"role": role})
                profile.save(ignore_permissions=True)
    doc.reload()
    if role not in frappe.get_roles(user):
        doc.add_roles(role)


def ensure_approver_access():
    from frappe.permissions import add_permission, update_permission_property

    ensure_approver_role()
    for user in APPROVER_USERS:
        if frappe.db.exists("User", user) and not frappe.db.exists(
                "Has Role", {"parent": user, "role": APPROVER_ROLE, "parenttype": "User"}):
            _grant_role(user, APPROVER_ROLE)
    if not frappe.db.exists("Custom DocPerm", {"parent": "Quotation", "role": APPROVER_ROLE, "permlevel": 0}):
        add_permission("Quotation", APPROVER_ROLE, 0)
        for prop in ("read", "write", "submit", "cancel", "amend", "print", "email", "report", "export"):
            update_permission_property("Quotation", APPROVER_ROLE, 0, prop, 1)


WORKFLOW_NAME = "IPSOL Quotation Approval"


def ensure_quotation_workflow():
    """Draft -> Send for Approval -> Ahmad Ali approves (= submitted, ready to email)."""
    if frappe.db.exists("Workflow", WORKFLOW_NAME):
        _dedupe_workflow_actions()
        return
    for state, style in (("Draft", ""), ("Pending Approval", "Warning"), ("Approved", "Success"),
                         ("Rejected", "Danger"), ("Cancelled", "Inverse")):
        if not frappe.db.exists("Workflow State", state):
            frappe.get_doc({"doctype": "Workflow State", "workflow_state_name": state, "style": style}).insert(
                ignore_permissions=True)
    for action in ("Send for Approval", "Approve", "Reject", "Cancel"):
        if not frappe.db.exists("Workflow Action Master", action):
            frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": action}).insert(
                ignore_permissions=True)
    sales = ("Sales User", "Sales Manager")
    # one transition per button: Sales Managers hold Sales User too, and two rows
    # for the same action show the button twice.
    transitions = [
        {"state": "Draft", "action": "Send for Approval", "next_state": "Pending Approval", "allowed": "Sales User"},
        {"state": "Rejected", "action": "Send for Approval", "next_state": "Pending Approval", "allowed": "Sales User"},
    ]
    transitions += [
        {"state": "Pending Approval", "action": "Approve", "next_state": "Approved", "allowed": APPROVER_ROLE},
        {"state": "Pending Approval", "action": "Reject", "next_state": "Rejected", "allowed": APPROVER_ROLE},
        {"state": "Approved", "action": "Cancel", "next_state": "Cancelled", "allowed": APPROVER_ROLE},
    ]
    for t in transitions:
        t["allow_self_approval"] = 1
    states = []
    for role in sales:
        states += [{"state": "Draft", "doc_status": "0", "allow_edit": role},
                   {"state": "Rejected", "doc_status": "0", "allow_edit": role}]
    states += [
        {"state": "Pending Approval", "doc_status": "0", "allow_edit": APPROVER_ROLE},
        {"state": "Approved", "doc_status": "1", "allow_edit": APPROVER_ROLE},
        {"state": "Cancelled", "doc_status": "2", "allow_edit": APPROVER_ROLE},
    ]
    # Workflow states must be unique per state name: keep the first role for each.
    seen, unique_states = set(), []
    for s in states:
        if s["state"] not in seen:
            seen.add(s["state"])
            unique_states.append(s)
    frappe.get_doc({"doctype": "Workflow", "workflow_name": WORKFLOW_NAME, "document_type": "Quotation",
                    "is_active": 1, "send_email_alert": 0, "override_status": 0,
                    "workflow_state_field": "workflow_state",
                    "states": unique_states, "transitions": transitions}).insert(ignore_permissions=True)


def _dedupe_workflow_actions():
    """Keep one transition per (state, action) on the live workflow, preferring
    Sales User for 'Send for Approval' and the approver for the rest."""
    wf = frappe.get_doc("Workflow", WORKFLOW_NAME)
    preferred = {"Send for Approval": "Sales User"}
    keep, seen = [], {}
    for t in wf.transitions:
        key = (t.state, t.action)
        if key not in seen:
            seen[key] = len(keep)
            keep.append(t)
        elif t.allowed == preferred.get(t.action, APPROVER_ROLE):
            keep[seen[key]] = t
    if len(keep) != len(wf.transitions):
        wf.transitions = keep
        for i, t in enumerate(wf.transitions, 1):
            t.idx = i
        wf.save(ignore_permissions=True)


PRINT_FORMAT = "IPSOL Quotation"
UNPRICED_FORMAT = "IPSOL Quotation (Unpriced)"


def ensure_quotation_print_format():
    import os

    path = os.path.join(os.path.dirname(__file__), "print_formats", "quotation.html")
    html = open(path, encoding="utf-8").read()
    if frappe.db.exists("Print Format", PRINT_FORMAT):
        if frappe.db.get_value("Print Format", PRINT_FORMAT, "html") != html:
            frappe.db.set_value("Print Format", PRINT_FORMAT, "html", html)
    else:
        frappe.get_doc({"doctype": "Print Format", "name": PRINT_FORMAT, "doc_type": "Quotation",
                        "module": "IPSOL Comms", "standard": "No", "custom_format": 1,
                        "print_format_type": "Jinja", "html": html, "disabled": 0}).insert(ignore_permissions=True)
    unpriced = html.replace("{%- set unpriced = false -%}", "{%- set unpriced = true -%}", 1)
    if frappe.db.exists("Print Format", UNPRICED_FORMAT):
        if frappe.db.get_value("Print Format", UNPRICED_FORMAT, "html") != unpriced:
            frappe.db.set_value("Print Format", UNPRICED_FORMAT, "html", unpriced)
    else:
        frappe.get_doc({"doctype": "Print Format", "name": UNPRICED_FORMAT, "doc_type": "Quotation",
                        "module": "IPSOL Comms", "standard": "No", "custom_format": 1,
                        "print_format_type": "Jinja", "html": unpriced, "disabled": 0}).insert(ignore_permissions=True)
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter
    make_property_setter("Quotation", None, "default_print_format", PRINT_FORMAT, "Data", for_doctype=True)


def ensure_case_status_options():
    """Keep the Case Status choices in step with the stages in code."""
    from ipsol_comms.services.case_status import ALL_STATUSES

    options = "\n".join(ALL_STATUSES)
    name = frappe.db.get_value("Custom Field", {"dt": "Opportunity", "fieldname": "custom_case_status"}, "name")
    if name and frappe.db.get_value("Custom Field", name, "options") != options:
        frappe.db.set_value("Custom Field", name, "options", options)
        frappe.clear_cache(doctype="Opportunity")


def fill_opportunity_owners():
    """Opportunity Owner from the round-robin assignment where it is still empty."""
    rows = frappe.get_all("Opportunity", filters={"opportunity_owner": ["is", "not set"]},
                          fields=["name", "_assign"], limit=0)
    for row in rows:
        try:
            users = frappe.parse_json(row._assign or "[]")
        except Exception:
            users = []
        if users:
            frappe.db.set_value("Opportunity", row.name, "opportunity_owner", users[0], update_modified=False)


def ensure_phase2():
    for step in (ensure_phase2_fields, ensure_approver_access, ensure_quotation_workflow,
                 ensure_quotation_print_format, ensure_case_status_options, fill_opportunity_owners):
        try:
            step()
        except Exception:
            frappe.log_error(title=f"IPSOL Comms Phase 2 setup step {step.__name__} failed")


# ----------------------------------------------------------------- Phase 3
_TERM_SPECS = [  # same fieldnames as on the Quotation, so they carry over to the order
    ("custom_mtc", "MTC", "Data"), ("custom_marking_packing", "Marking & Packing", "Data"),
    ("custom_validity", "Validity", "Data"), ("custom_payment_terms_text", "Payment Terms (printed)", "Data"),
    ("custom_taxes_text", "Taxes", "Data"), ("custom_tolerance", "Tolerance of Dimension", "Data"),
    ("custom_certificates", "Certificates", "Data"), ("custom_packing", "Packing", "Data"),
    ("custom_documentation", "Documentation", "Small Text"),
    ("custom_general_conditions", "General Conditions", "Small Text"),
    ("custom_bank_charges", "Bank Charges", "Small Text"), ("custom_additional_terms", "Additional Terms", "Small Text"),
]


def _chain(doctype, start_after, specs):
    rows, after = [], start_after
    for name, label, kind in specs:
        rows.append((doctype, name, label, kind, "", after, {}))
        after = name
    return rows


# A conversation tab goes right after the main "Details" tab: a Tab Break placed
# first on a form would take over every detail field.
FIRST_TAB = "__after_details__"


def _after_details(meta, own):
    fields = [f for f in meta.fields if f.fieldname not in own]
    for i, f in enumerate(fields):
        if f.fieldtype == "Tab Break" and i:
            return fields[i - 1].fieldname
    return fields[-1].fieldname if fields else ""


PHASE3_FIELDS = [
    ("Sales Order", "custom_pi_no", "Proforma Invoice No.", "Data", "", "po_date",
     {"read_only": 1, "no_copy": 1, "in_standard_filter": 1, "bold": 1,
      "description": "Given on submit: PI-<case>-R00, R01 for an amended order."}),
    ("Sales Order", "custom_customer_po_file", "Customer PO (file)", "Attach", "", "custom_pi_no", {}),
    ("Sales Order", "custom_customer_ref", "Customer Reference (Your Ref.)", "Data", "", "custom_customer_po_file", {}),
    ("Sales Order", "custom_customer_ref_date", "Customer RFQ Date", "Date", "", "custom_customer_ref", {}),
    ("Sales Order", "custom_costing_sheet", "Costing Sheet", "Link", "Costing Sheet", "custom_customer_ref_date",
     {"read_only": 1}),
    ("Sales Order", "custom_shipment_mode", "Shipment Mode", "Select", "\nSea\nAir\nSea or Air\nRoad\nCourier\nLocal Delivery",
     "named_place", {}),
    ("Sales Order", "custom_port_of_loading", "Port of Loading", "Data", "", "custom_shipment_mode", {}),
    ("Sales Order", "custom_port_of_discharge", "Port of Discharge", "Data", "", "custom_port_of_loading", {}),
    ("Sales Order", "custom_freight_amount", "Freight + Docs Charged", "Currency", "currency",
     "custom_port_of_discharge", {}),
    ("Sales Order", "custom_payment_section", "Payment & Shipping Parties", "Section Break", "", "terms", {}),
    ("Sales Order", "custom_payment_method", "Payment Method", "Select",
     PAYMENT_METHODS,
     "custom_payment_section", {}),
    ("Sales Order", "custom_our_bank_account", "Our Bank Account (printed on PI)", "Link", "Bank Account",
     "custom_payment_method", {"description": "Picked automatically by the order currency."}),
    ("Sales Order", "custom_letter_of_credit", "Letter of Credit", "Link", "Letter of Credit",
     "custom_our_bank_account", {}),
    ("Sales Order", "custom_cad_collection", "CAD Collection", "Link", "CAD Collection", "custom_letter_of_credit",
     {"read_only": 1, "no_copy": 1}),
    ("Sales Order", "custom_advance_payment", "Advance Payment", "Link", "Advance Payment", "custom_cad_collection",
     {"read_only": 1, "no_copy": 1}),
    ("Sales Order", "custom_partial_shipment", "Partial Shipment", "Select", "Not Allowed\nAllowed",
     "custom_advance_payment", {"default": "Not Allowed",
                                "description": "Allowed: up to 3 shipments, each with its own documents. An LC's setting is used when one is linked."}),
    ("Sales Order", "custom_payment_col", "", "Column Break", "", "custom_partial_shipment", {}),
    ("Sales Order", "custom_bank_contract_no", "Customer Bank Contract No.", "Data", "", "custom_payment_col", {}),
    ("Sales Order", "custom_bank_contract_date", "Bank Contract Date", "Date", "", "custom_bank_contract_no", {}),
    ("Sales Order", "custom_customer_bank", "Customer's Bank (name, branch, address, SWIFT)", "Small Text", "",
     "custom_bank_contract_date", {}),
    ("Sales Order", "custom_parties_section", "", "Section Break", "", "custom_customer_bank", {}),
    ("Sales Order", "custom_consignee", "Consignee", "Small Text", "", "custom_parties_section",
     {"description": "For CAD / LC usually the customer's bank. Printed on the PI, invoice, packing list and BL/AWB."}),
    ("Sales Order", "custom_parties_col", "", "Column Break", "", "custom_consignee", {}),
    ("Sales Order", "custom_notify_party", "Notify Party", "Small Text", "", "custom_parties_col", {}),
    ("Sales Order", "custom_so_terms_section", "Sales Terms & Conditions", "Section Break", "", "custom_notify_party",
     {"description": "Carried over from the quotation."}),
] + _chain("Sales Order", "custom_so_terms_section", _TERM_SPECS) + [
    ("Sales Order Item", "custom_delivery", "Delivery", "Data", "", "qty", {"in_list_view": 1, "columns": 1}),
    ("Purchase Order", "custom_payment_method", "Supplier Payment Method", "Select", PAYMENT_METHODS,
     "payment_terms_template", {"description": "How we pay this supplier - any method, not only LC."}),
    ("Purchase Order", "custom_payment_terms_text", "Supplier Payment Terms (printed)", "Data", "",
     "custom_payment_method", {}),
    # PO print details (IPSOL NIKEON Purchase Order print format)
    ("Purchase Order", "custom_po_print_section", "Supplier PO Print Details", "Section Break", "",
     "custom_payment_terms_text", {"collapsible": 1}),
    ("Purchase Order", "custom_attention", "Attention", "Data", "", "custom_po_print_section", {"allow_on_submit": 1}),
    ("Purchase Order", "custom_attention_designation", "Attention Designation", "Data", "", "custom_attention",
     {"allow_on_submit": 1}),
    ("Purchase Order", "custom_po_subject", "PO Subject", "Data", "", "custom_attention_designation",
     {"allow_on_submit": 1}),
    ("Purchase Order", "custom_po_print_col", "", "Column Break", "", "custom_po_subject", {}),
    ("Purchase Order", "custom_supplier_reference", "Supplier Reference", "Data", "", "custom_po_print_col",
     {"allow_on_submit": 1}),
    ("Purchase Order", "custom_our_reference", "Our Reference", "Data", "", "custom_supplier_reference",
     {"allow_on_submit": 1}),
    ("Purchase Order", "custom_mode_of_shipment", "Mode of Shipment", "Data", "", "custom_our_reference",
     {"allow_on_submit": 1}),
    ("Purchase Order", "custom_special_instructions", "Special Instructions (page 2)", "Text Editor", "",
     "custom_mode_of_shipment", {"allow_on_submit": 1}),
    # How the customer wants our offer: one priced PDF, or priced + unpriced (technical) PDF (e.g. FFC)
    ("Customer", "custom_ipsol_offer_format", "Offer Format", "Select", "Priced PDF\nPriced + Unpriced", "customer_group",
     {"default": "Priced PDF"}),
    # Supplier Conversation tab
    ("Purchase Order", "custom_ipsol_po_conv_tab", "Supplier Conversation", "Tab Break", "", FIRST_TAB, {}),
    ("Purchase Order", "custom_ipsol_po_threads", "Supplier Conversation", "HTML", "", "custom_ipsol_po_conv_tab", {}),
]

# Customer documents showing their case's customer conversation (add future ones here).
CASE_CONVERSATION_DOCTYPES = ("Sales Order", "Delivery Note", "Sales Invoice")  # Letter of Credit: in its JSON
for _dt in CASE_CONVERSATION_DOCTYPES:
    PHASE3_FIELDS += [
        (_dt, "custom_customer_conversation", "Customer Conversation", "Tab Break", "", FIRST_TAB, {}),
        (_dt, "custom_customer_email_threads", "Customer Email Threads", "HTML", "", "custom_customer_conversation", {}),
    ]

PI_FORMAT = "IPSOL Proforma Invoice"


def ensure_phase3_fields():
    for doctype, name, label, kind, options, after, extra in PHASE3_FIELDS:
        meta = frappe.get_meta(doctype, cached=False)
        existing = meta.get_field(name)
        if existing:
            if existing.fieldtype != kind:
                frappe.throw(f"IPSOL Comms will not overwrite {doctype}.{name} ({existing.fieldtype} vs {kind}).")
            if kind == "Select" and options and existing.options != options:
                custom = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": name}, "name")
                if custom:   # our own choice lists (e.g. a new payment method) stay up to date
                    frappe.db.set_value("Custom Field", custom, "options", options)
            continue
        if after == FIRST_TAB:
            after = _after_details(meta, {name})
        data = {"doctype": "Custom Field", "dt": doctype, "fieldname": name, "label": label,
                "fieldtype": kind, "insert_after": after if meta.get_field(after) else ""}
        if options:
            data["options"] = options
        data.update(extra)
        frappe.get_doc(data).insert(ignore_permissions=True)
    for doctype in {d for d, *_ in PHASE3_FIELDS}:
        frappe.clear_cache(doctype=doctype)


def ensure_pi_print_format():
    import os

    html = open(os.path.join(os.path.dirname(__file__), "print_formats", "quotation.html"), encoding="utf-8").read()
    if frappe.db.exists("Print Format", PI_FORMAT):
        if frappe.db.get_value("Print Format", PI_FORMAT, "html") != html:
            frappe.db.set_value("Print Format", PI_FORMAT, "html", html)
    else:
        frappe.get_doc({"doctype": "Print Format", "name": PI_FORMAT, "doc_type": "Sales Order",
                        "module": "IPSOL Comms", "standard": "No", "custom_format": 1,
                        "print_format_type": "Jinja", "html": html, "disabled": 0}).insert(ignore_permissions=True)
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter
    make_property_setter("Sales Order", None, "default_print_format", PI_FORMAT, "Data", for_doctype=True)


def ensure_phase3():
    from ipsol_comms.services.orders import ensure_internal_parties

    for step in (ensure_phase3_fields, ensure_pi_print_format, ensure_internal_parties):
        try:
            step()
        except Exception:
            frappe.log_error(title=f"IPSOL Comms Phase 3 setup step {step.__name__} failed")


# ----------------------------------------------------------------- Phase 4
PHASE4_FIELDS = [
    ("Sales Invoice", "custom_ci_no", "Commercial Invoice No.", "Data", "", "po_date",
     {"read_only": 1, "no_copy": 1, "in_standard_filter": 1, "bold": 1,
      "description": "Given on submit: CI-<case>-R00."}),
    ("Sales Invoice", "custom_shipment_file", "Shipment File", "Link", "Shipment File", "custom_ci_no", {}),
    ("Sales Invoice", "custom_pi_no", "Proforma Invoice No.", "Data", "", "custom_shipment_file", {"read_only": 1}),
    ("Sales Invoice", "custom_shipment_mode", "Shipment Mode", "Select", "\nSea\nAir\nSea or Air\nRoad\nCourier\nLocal Delivery",
     "custom_pi_no", {}),
    ("Sales Invoice", "custom_port_of_loading", "Port of Loading", "Data", "", "custom_shipment_mode", {}),
    ("Sales Invoice", "custom_port_of_discharge", "Port of Discharge", "Data", "", "custom_port_of_loading", {}),
    ("Sales Invoice", "custom_freight_amount", "Freight + Docs Charged", "Currency", "currency",
     "custom_port_of_discharge", {}),
    ("Sales Invoice", "custom_payment_method", "Payment Method", "Data", "", "custom_freight_amount", {}),
    ("Sales Invoice", "custom_letter_of_credit", "Letter of Credit", "Link", "Letter of Credit",
     "custom_payment_method", {}),
    ("Sales Invoice", "custom_bank_contract_no", "Customer Bank Contract No.", "Data", "",
     "custom_letter_of_credit", {}),
    ("Sales Invoice", "custom_bank_contract_date", "Bank Contract Date", "Date", "", "custom_bank_contract_no", {}),
    # local delivery (IPSOL): who carried it, courier tracking, and the customer's signed copy
    ("Delivery Note", "custom_delivery_by", "Delivered By", "Select",
     "\nOwn Vehicle\nTransporter\nCourier\nCustomer Pickup", "lr_date", {"allow_on_submit": 1}),
    ("Delivery Note", "custom_courier_company", "Courier Company", "Data", "", "custom_delivery_by",
     {"allow_on_submit": 1, "depends_on": "eval:doc.custom_delivery_by=='Courier'",
      "description": "TCS, Leopards, M&P, DHL ..."}),
    ("Delivery Note", "custom_tracking_no", "Courier CN / Tracking No.", "Data", "", "custom_courier_company",
     {"allow_on_submit": 1}),
    ("Delivery Note", "custom_received_section", "Customer Receipt", "Section Break", "", "custom_tracking_no", {}),
    ("Delivery Note", "custom_received_on", "Received by Customer On", "Date", "", "custom_received_section",
     {"allow_on_submit": 1}),
    ("Delivery Note", "custom_received_by", "Received By (name / GRN)", "Data", "", "custom_received_on",
     {"allow_on_submit": 1}),
    ("Delivery Note", "custom_received_copy", "Signed & Stamped Copy", "Attach", "", "custom_received_by",
     {"allow_on_submit": 1, "description": "Scan of the DN signed and stamped by the customer - needed to bill / get paid."}),
    ("Company", "custom_document_signatory", "Document Signatory", "Data", "", "default_letter_head",
     {"default": "Syed Muhammad Wasi Nauman",
      "description": "Name printed in the sign & stamp box of CI, PL, BL/AWB drafts, DN and bank covers."}),
    ("Company", "custom_signatory_designation", "Signatory Designation", "Data", "", "custom_document_signatory", {}),
]

SHIPPING_PRINTS = [
    ("IPSOL Packing List", "Shipment File", "packing_list.html"),
    ("IPSOL Draft BL Instruction", "Shipment File", "bl_instruction.html"),
    ("IPSOL Draft AWB Instruction", "Shipment File", "awb_instruction.html"),
    ("IPSOL Commercial Invoice", "Sales Invoice", "commercial_invoice.html"),
    ("IPSOL Delivery Note", "Delivery Note", "delivery_note.html"),
]


def ensure_phase4_fields():
    for doctype, name, label, kind, options, after, extra in PHASE4_FIELDS:
        meta = frappe.get_meta(doctype, cached=False)
        existing = meta.get_field(name)
        if existing:
            if existing.fieldtype != kind:
                frappe.throw(f"IPSOL Comms will not overwrite {doctype}.{name} ({existing.fieldtype} vs {kind}).")
            custom = frappe.db.get_value("Custom Field", {"dt": doctype, "fieldname": name})
            if custom and extra.get("description") and existing.description != extra["description"]:
                frappe.db.set_value("Custom Field", custom, "description", extra["description"])
            continue
        data = {"doctype": "Custom Field", "dt": doctype, "fieldname": name, "label": label,
                "fieldtype": kind, "insert_after": after if meta.get_field(after) else ""}
        if options:
            data["options"] = options
        data.update(extra)
        frappe.get_doc(data).insert(ignore_permissions=True)
    for dt in ("Sales Invoice", "Delivery Note", "Company"):
        frappe.clear_cache(doctype=dt)


def ensure_shipping_prints():
    import os

    base = os.path.join(os.path.dirname(__file__), "print_formats")
    for name, doctype, filename in SHIPPING_PRINTS:
        html = open(os.path.join(base, filename), encoding="utf-8").read()
        if frappe.db.exists("Print Format", name):
            if frappe.db.get_value("Print Format", name, "html") != html:
                frappe.db.set_value("Print Format", name, "html", html)
            continue
        frappe.get_doc({"doctype": "Print Format", "name": name, "doc_type": doctype, "module": "IPSOL Comms",
                        "standard": "No", "custom_format": 1, "print_format_type": "Jinja", "html": html,
                        "disabled": 0}).insert(ignore_permissions=True)
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter
    make_property_setter("Shipment File", None, "default_print_format", "IPSOL Packing List", "Data",
                         for_doctype=True)
    make_property_setter("Delivery Note", None, "default_print_format", "IPSOL Delivery Note", "Data",
                         for_doctype=True)


def ensure_phase4():
    for step in (ensure_phase4_fields, ensure_shipping_prints):
        try:
            step()
        except Exception:
            frappe.log_error(title=f"IPSOL Comms Phase 4 setup step {step.__name__} failed")


# ----------------------------------------------------------------- Phase 5
PHASE5_PRINTS = [
    ("IPSOL Export Collection (Bank)", "CAD Collection", "bank_collection.html"),
    ("IPSOL LC Presentation (Bank)", "Letter of Credit", "bank_lc_presentation.html"),
]


def ensure_phase5_fields():
    meta = frappe.get_meta("Sales Invoice", cached=False)
    if not meta.get_field("custom_indent_order"):
        frappe.get_doc({"doctype": "Custom Field", "dt": "Sales Invoice", "fieldname": "custom_indent_order",
                        "label": "Indent Order", "fieldtype": "Link", "options": "Indent Order",
                        "insert_after": "custom_shipment_file" if meta.get_field("custom_shipment_file") else "",
                        "read_only": 1, "no_copy": 1}).insert(ignore_permissions=True)
        frappe.clear_cache(doctype="Sales Invoice")


def ensure_phase5_prints():
    import os

    base = os.path.join(os.path.dirname(__file__), "print_formats")
    for name, doctype, filename in PHASE5_PRINTS:
        html = open(os.path.join(base, filename), encoding="utf-8").read()
        if frappe.db.exists("Print Format", name):
            if frappe.db.get_value("Print Format", name, "html") != html:
                frappe.db.set_value("Print Format", name, "html", html)
            continue
        frappe.get_doc({"doctype": "Print Format", "name": name, "doc_type": doctype, "module": "IPSOL Comms",
                        "standard": "No", "custom_format": 1, "print_format_type": "Jinja", "html": html,
                        "disabled": 0}).insert(ignore_permissions=True)


def ensure_phase5():
    from ipsol_comms.services.accounting import ensure_accounting

    for step in (ensure_phase5_fields, ensure_phase5_prints, ensure_accounting):
        try:
            step()
        except Exception:
            frappe.log_error(title=f"IPSOL Comms Phase 5 setup step {step.__name__} failed")


# ----------------------------------------------------------------- Outreach
OUTREACH_TEMPLATES = {
    "IPSOL Outreach - Introduction": (
        "IPSOL International: valves, piping and sealing supply for {{ company_name }}",
        """<p>{{ greeting }},</p>
<p>I would like to introduce <b>IPSOL INTERNATIONAL (PRIVATE) LIMITED</b>, a Lahore-based supplier of
industrial materials to process plants across Pakistan.</p>
<p>We supply valves, pipes and fittings, gaskets and seals, fasteners, hoses, insulation, structural
steel and urea-grade products, and we are authorized partners of international brands including
<b>JC Valves, BHDT, Fittinox, SKP, Sealmet and Christof Group</b>.</p>
<p>We would welcome the opportunity to be registered as an approved vendor with {{ company_name }}
and to introduce our range to your procurement and maintenance teams. Could you let me know the right
person for vendor registration, or forward this email to them?</p>
<p style="color:#888;font-size:11px">If this is not relevant to you, just reply REMOVE and we will
not email you again.</p>"""),
    "IPSOL Outreach - Visit Request": (
        "IPSOL International: request for a short meeting at {{ company_name }}",
        """<p>{{ greeting }},</p>
<p>Following my email a few days ago, I would like to request a short meeting (about 20 minutes) with
your procurement and maintenance teams at {{ company_name }}.</p>
<p>In the meeting we would present the brands we represent, share our company profile and
authorization letters, and complete your vendor registration requirements.</p>
<p>Our team will call you in the next few days to agree a convenient date, or you may simply reply with
a date and time that suits you.</p>
<p style="color:#888;font-size:11px">If this is not relevant to you, just reply REMOVE and we will
not email you again.</p>"""),
    "IPSOL Outreach - Company Profile": (
        "IPSOL International: company profile and vendor registration documents",
        """<p>{{ greeting }},</p>
<p>Thank you for your time. As discussed, please find attached our company profile, line card and the
authorization letters of the brands we represent.</p>
<p>Please let us know the vendor registration forms or documents {{ company_name }} requires and we
will return them promptly. We would also be glad to receive your current requirements and price
them for you.</p>"""),
}

OUTREACH_DEFAULTS = {"email_account": "Ahmad Ali Khan", "company": "IPSOL INTERNATIONAL (PRIVATE) LIMITED",
                     "daily_limit": 100, "visit_after_days": 3, "call_after_days": 2, "start_hour": 9,
                     "end_hour": 17, "send_on_saturday": 1,
                     "intro_template": "IPSOL Outreach - Introduction",
                     "visit_template": "IPSOL Outreach - Visit Request",
                     "profile_template": "IPSOL Outreach - Company Profile"}


def ensure_outreach():
    """Default email templates (edit them freely afterwards) and settings."""
    try:
        for name, (subject, html) in OUTREACH_TEMPLATES.items():
            if not frappe.db.exists("Email Template", name):
                frappe.get_doc({"doctype": "Email Template", "name": name, "subject": subject, "use_html": 1,
                                "response_html": html}).insert(ignore_permissions=True)
        if not frappe.db.exists("DocType", "Outreach Settings") or frappe.db.get_default("ipsol_outreach_defaults"):
            return
        for field, value in OUTREACH_DEFAULTS.items():
            if field == "email_account" and not frappe.db.exists("Email Account", value):
                continue
            if field == "company" and not frappe.db.exists("Company", value):
                continue
            if frappe.db.get_single_value("Outreach Settings", field) in (None, "", 0):
                frappe.db.set_single_value("Outreach Settings", field, value)
        frappe.db.set_default("ipsol_outreach_defaults", "1")   # once: later edits are kept
    except Exception:
        frappe.log_error(title="IPSOL Comms setup step ensure_outreach failed")


# ------------------------------------------------------------ Landed cost
# Starting charges for each template: estimates to replace with your clearing
# agent's and transporter's real rates (edit the templates freely).
LANDED_TEMPLATES = {
    "Sea FCL - Karachi": ("Sea", "Karachi Port (KICT / PICT / SAPT)", [
        ("Clearing agent fee", "Fixed", 0, 25000, "Value"),
        ("Port / terminal handling", "Per Container", 1, 35000, "Value"),
        ("Shipping line DO and local charges", "Per Container", 1, 30000, "Value"),
        ("Examination and lab test", "Fixed", 0, 10000, "Value"),
        ("Demurrage / detention allowance", "Per Container", 1, 15000, "Value"),
        ("Sindh infrastructure cess", "% of Assessable Value", 0, 1.25, "Value"),
        ("Inland transport to customer", "Per Container", 1, 60000, "Weight"),
        ("Unloading at site", "Fixed", 0, 5000, "Weight"),
        ("Bank / LC / remittance charges", "% of CIF", 0, 0.5, "Value"),
        ("SWIFT and courier of documents", "Fixed", 0, 8000, "Value"),
        ("Financing cost (60 days)", "% of CIF", 0, 1.0, "Value")]),
    "Sea LCL - Karachi": ("Sea", "Karachi Port (KICT / PICT / SAPT)", [
        ("Clearing agent fee", "Fixed", 0, 20000, "Value"),
        ("CFS / port handling", "Fixed", 0, 25000, "Weight"),
        ("Shipping line DO and local charges", "Fixed", 0, 15000, "Value"),
        ("Examination and lab test", "Fixed", 0, 8000, "Value"),
        ("Sindh infrastructure cess", "% of Assessable Value", 0, 1.25, "Value"),
        ("Inland transport to customer", "Fixed", 0, 25000, "Weight"),
        ("Bank / LC / remittance charges", "% of CIF", 0, 0.5, "Value"),
        ("SWIFT and courier of documents", "Fixed", 0, 8000, "Value"),
        ("Financing cost (60 days)", "% of CIF", 0, 1.0, "Value")]),
    "Air - Lahore": ("Air", "Lahore Airport", [
        ("Clearing agent fee", "Fixed", 0, 15000, "Value"),
        ("Airport handling and storage", "Per Kg", 0, 60, "Weight"),
        ("Airline DO charges", "Fixed", 0, 10000, "Value"),
        ("Transport to customer", "Fixed", 0, 15000, "Weight"),
        ("Bank / remittance charges", "% of CIF", 0, 0.5, "Value"),
        ("SWIFT charges", "Fixed", 0, 5000, "Value"),
        ("Financing cost (30 days)", "% of CIF", 0, 0.5, "Value")]),
    "Air - Karachi": ("Air", "Karachi Airport", [
        ("Clearing agent fee", "Fixed", 0, 15000, "Value"),
        ("Airport handling and storage", "Per Kg", 0, 60, "Weight"),
        ("Airline DO charges", "Fixed", 0, 10000, "Value"),
        ("Sindh infrastructure cess", "% of Assessable Value", 0, 1.25, "Value"),
        ("Transport to customer", "Fixed", 0, 25000, "Weight"),
        ("Bank / remittance charges", "% of CIF", 0, 0.5, "Value"),
        ("SWIFT charges", "Fixed", 0, 5000, "Value"),
        ("Financing cost (30 days)", "% of CIF", 0, 0.5, "Value")]),
    "Courier": ("Courier", "", [
        ("Courier clearance and delivery", "Fixed", 0, 5000, "Value"),
        ("Bank / remittance charges", "% of CIF", 0, 0.5, "Value")]),
}


def ensure_landed_cost_fields():
    opp = frappe.get_meta("Opportunity", cached=False)
    if not opp.get_field("custom_linked_inquiry"):
        frappe.get_doc({"doctype": "Custom Field", "dt": "Opportunity", "fieldname": "custom_linked_inquiry",
                        "label": "Linked inter-company inquiry", "fieldtype": "Link", "options": "Opportunity",
                        "insert_after": "company", "read_only": 1, "no_copy": 1,
                        "description": "IPSOL inquiry <-> the NIKEON inquiry that sources it"}).insert(ignore_permissions=True)
        frappe.clear_cache(doctype="Opportunity")
    for dt, fieldname, label, options, after in (
            ("Quotation", "custom_landed_cost_sheet", "Landed Cost Sheet", "Landed Cost Sheet", "custom_costing_sheet"),
            ("Item", "custom_pct_code", "PCT / HS Code (Pakistan)", "PCT Code", "item_group")):
        meta = frappe.get_meta(dt, cached=False)
        if meta.get_field(fieldname):
            continue
        frappe.get_doc({"doctype": "Custom Field", "dt": dt, "fieldname": fieldname, "label": label,
                        "fieldtype": "Link", "options": options,
                        "insert_after": after if meta.get_field(after) else "",
                        "no_copy": 1 if dt == "Quotation" else 0,
                        "read_only": 1 if dt == "Quotation" else 0}).insert(ignore_permissions=True)
        frappe.clear_cache(doctype=dt)


def ensure_landed_cost_templates():
    for name, (mode, entry, charges) in LANDED_TEMPLATES.items():
        if frappe.db.exists("Landed Cost Template", name):
            continue
        doc = frappe.get_doc({"doctype": "Landed Cost Template", "template_name": name, "shipment_mode": mode,
                              "entry_point": entry or None,
                              "notes": "Starting estimates: replace with your clearing agent's and transporter's rates."})
        for charge, basis, qty, rate, by in charges:
            doc.append("charges", {"charge": charge, "basis": basis, "quantity": qty or None, "rate": rate,
                                   "allocate_by": by})
        doc.insert(ignore_permissions=True)


def ensure_landed_cost_settings():
    """Write the defaults once (a never-saved single has none)."""
    if frappe.db.get_single_value("Landed Cost Settings", "default_margin"):
        return
    doc = frappe.get_doc("Landed Cost Settings")
    for field in doc.meta.fields:
        if field.default and field.fieldtype not in ("Section Break", "Column Break") and not doc.get(field.fieldname):
            doc.set(field.fieldname, field.default)
    doc.save(ignore_permissions=True)


def ensure_gst_accounts():
    from ipsol_comms.services.landed_cost import _gst_account, _gst_rate_on_account

    company = frappe.db.get_value("Company", {"abbr": "IPSOL"}, "name")
    account = company and _gst_account(company)
    if account:
        _gst_rate_on_account(account, frappe.db.get_single_value("Landed Cost Settings", "customer_gst") or 18)


def ensure_landed_cost():
    for step in (ensure_landed_cost_settings, ensure_landed_cost_fields, ensure_landed_cost_templates,
                 ensure_gst_accounts):
        try:
            step()
        except Exception:
            frappe.log_error(title=f"IPSOL Comms landed cost setup step {step.__name__} failed")


# ---------------------------------------------------------------- Marketing
_MKT_CLOSE = "<p>Best regards,</p>"
_MKT_RFQ = ('<p>Please send your requirements to <a href="mailto:{{ rfq_email }}">{{ rfq_email }}</a> or simply '
            'reply to this email. We respond with a complete techno-commercial offer within <b>48 hours</b>.</p>')
_MKT_PROJECTS = ('{% if projects %}<table style="border-collapse:collapse;font-size:13px;margin:6px 0">'
                 '<tr style="background:#f2f4f8"><th style="border:1px solid #ccd;padding:4px 8px">Project</th>'
                 '<th style="border:1px solid #ccd;padding:4px 8px">End Client</th>'
                 '<th style="border:1px solid #ccd;padding:4px 8px">Stage</th>'
                 '<th style="border:1px solid #ccd;padding:4px 8px">Expected RFQ</th>'
                 '<th style="border:1px solid #ccd;padding:4px 8px">Items we can supply</th></tr>'
                 '{% for p in projects %}<tr><td style="border:1px solid #ccd;padding:4px 8px">{{ p.project_name }}</td>'
                 '<td style="border:1px solid #ccd;padding:4px 8px">{{ p.end_client or "" }}</td>'
                 '<td style="border:1px solid #ccd;padding:4px 8px">{{ p.stage or "" }}</td>'
                 '<td style="border:1px solid #ccd;padding:4px 8px">{{ p.expected_rfq or "" }}</td>'
                 '<td style="border:1px solid #ccd;padding:4px 8px">{{ p.scope or "" }}</td></tr>{% endfor %}'
                 '</table>{% endif %}')
_MKT_FIRST_PROJECT = "{% if projects %}{{ projects[0].project_name }}{% else %}your current projects{% endif %}"

MARKETING_TEMPLATES = {
    "IPSOL Visit - Thank You - End User": (
        "Thank you for meeting us - {{ brand }} | {{ organization }}",
        "<p>{{ greeting }},</p>"
        "<p>Thank you for taking the time to meet with us at {{ organization }}. It was a pleasure to learn about "
        "your plant operations and maintenance priorities{% if profile_given %}, and we hope you will find our "
        "company profile useful{% endif %}.</p>"
        "{% if discussion %}<p><b>Summary of our discussion:</b></p>{{ discussion }}{% endif %}"
        "{% if interests %}<p><b>Products of interest:</b> {{ interests }}</p>{% endif %}"
        "{% if requirements %}<p><b>Requirements to quote:</b> {{ requirements }}</p>{% endif %}"
        "<p>To support your daily operations and inventory, we would be glad to receive:</p><ul>"
        "<li>your <b>spares and consumables list</b> or annual requirement for valves, gaskets, piping, fittings, "
        "plates and instruments</li>"
        "<li>any <b>critical or minimum-stock items</b> you would like us to keep ready for you</li>"
        "<li>requirements for your {% if next_shutdown %}shutdown on <b>{{ next_shutdown }}</b>"
        "{% else %}next shutdown / turnaround{% endif %}</li></ul>"
        + _MKT_RFQ +
        "<p>For breakdowns we support urgent deliveries from ready stock. As authorised partners of leading EU and US manufacturers, we supply "
        "genuine products with full traceability (EN 10204 3.1 certificates). Our e-profile and line card are "
        "attached for your team.</p>"
        "<p>Thank you once again for your time. We look forward to supporting {{ organization }}.</p>" + _MKT_CLOSE),
    "IPSOL Visit - Thank You - EPC": (
        "Thank you for meeting us - {{ brand }} | {{ organization }}",
        "<p>{{ greeting }},</p>"
        "<p>Thank you for taking the time to meet with us at {{ organization }}. It was a pleasure to learn about "
        "your current and upcoming projects{% if profile_given %}, and we hope you will find our company profile "
        "useful{% endif %}.</p>"
        "{% if discussion %}<p><b>Summary of our discussion:</b></p>{{ discussion }}{% endif %}"
        "{% if projects %}<p><b>Projects discussed:</b></p>{% endif %}" + _MKT_PROJECTS +
        "{% if interests %}<p><b>Products of interest:</b> {{ interests }}</p>{% endif %}"
        "<p>We would be pleased to support your bids and project execution. Kindly share:</p><ul>"
        "<li><b>material requisitions / bid packages</b> (datasheets, MTOs) for valves, piping, fittings, flanges, "
        "gaskets, plates and instruments</li>"
        "<li>your <b>vendor enlistment</b> requirements, so we are registered for your upcoming projects</li>"
        "<li>end-client <b>approved vendor lists</b> where manufacturer approval is needed</li></ul>"
        "<p>At bid stage we provide budgetary offers, technical clarifications and deviation lists within "
        "<b>48 hours</b>; at execution stage firm offers with complete documentation. Please send packages to "
        '<a href="mailto:{{ rfq_email }}">{{ rfq_email }}</a> or reply to this email.</p>'
        "<p>As authorised partners of leading EU and US manufacturers, we supply genuine products with full traceability. Our e-profile and "
        "line card are attached.</p>"
        "<p>Thank you once again for your time. We look forward to working with {{ organization }}.</p>"
        + _MKT_CLOSE),
    "IPSOL Visit - Follow-up 1 - End User": (
        "Re: Thank you for meeting us",
        "<p>{{ greeting }},</p><p>Further to our meeting, I wanted to check whether there are "
        "any current requirements we can quote for {{ organization }}. Even a short list of spares or consumables "
        "is enough for us to start.</p>" + _MKT_RFQ + _MKT_CLOSE),
    "IPSOL Visit - Follow-up 2 - End User": (
        "Re: Thank you for meeting us",
        "<p>{{ greeting }},</p><p>We keep ready stock of commonly used items such as gate, globe and check valves, "
        "spiral wound and ring joint gaskets, flanges, fittings and steel plates, which helps a lot during "
        "breakdowns.</p><p>If you share your fast-moving or critical spares list, we can propose a stock "
        "arrangement or a rate contract for your plant, so your team gets material without waiting for long "
        "procurement cycles.</p>" + _MKT_RFQ + _MKT_CLOSE),
    "IPSOL Visit - Follow-up 3 - End User": (
        "Re: Thank you for meeting us",
        "<p>{{ greeting }},</p><p>As authorised partners of leading EU and US manufacturers, we can offer direct-from-manufacturer pricing "
        "with complete certification.</p><p>If we are not yet registered in your vendor list, please let me know "
        "the registration process or forms and we will submit our documents right away. And if any purchase "
        "requisition is open on your side, we would be glad to quote it.</p>" + _MKT_RFQ + _MKT_CLOSE),
    "IPSOL Visit - Follow-up 4 - End User": (
        "Re: Thank you for meeting us",
        "<p>{{ greeting }},</p><p>As you plan {% if next_shutdown %}your shutdown on {{ next_shutdown }}"
        "{% else %}your next shutdown or turnaround{% endif %}, now is a good time to finalise long-lead items "
        "such as valves, gaskets and piping spares.</p><p>I will give you a call in the coming days to understand "
        "your requirements. In the meantime, you can send any list to "
        '<a href="mailto:{{ rfq_email }}">{{ rfq_email }}</a>.</p>' + _MKT_CLOSE),
    "IPSOL Visit - Follow-up 1 - EPC": (
        "Re: Thank you for meeting us",
        "<p>{{ greeting }},</p><p>Further to our meeting, could you please share the material "
        "requisitions or bid packages for " + _MKT_FIRST_PROJECT + "?</p>" + _MKT_PROJECTS + _MKT_RFQ + _MKT_CLOSE),
    "IPSOL Visit - Follow-up 2 - EPC": (
        "Re: Thank you for meeting us",
        "<p>{{ greeting }},</p><p>I wanted to check whether the bid package for " + _MKT_FIRST_PROJECT + " has been "
        "released. At bid stage we can support you with budgetary prices, technical clarifications and deviation "
        "lists, so your proposal is complete and competitive.</p>" + _MKT_RFQ + _MKT_CLOSE),
    "IPSOL Visit - Follow-up 3 - EPC": (
        "Re: Thank you for meeting us",
        "<p>{{ greeting }},</p><p>Our principal manufacturers are approved with many end clients. If your end "
        "client requires approved-vendor-list documents or reference lists for your projects, we can provide them "
        "promptly.</p><p>Please also let me know your vendor enlistment process, so we are registered before your "
        "next tenders.</p>" + _MKT_RFQ + _MKT_CLOSE),
    "IPSOL Visit - Follow-up 4 - EPC": (
        "Re: Thank you for meeting us",
        "<p>{{ greeting }},</p><p>Checking in on your project pipeline: are there new projects at FEED or bidding "
        "stage where we can support with valves, piping, gaskets, plates or instruments?</p><p>I will give you a "
        "call in the coming days. Packages can be sent any time to "
        '<a href="mailto:{{ rfq_email }}">{{ rfq_email }}</a>.</p>' + _MKT_CLOSE),
}

MARKETING_DEFAULTS = {"email_account": "Ahmad Ali Khan", "company": "IPSOL INTERNATIONAL (PRIVATE) LIMITED",
                      "rfq_email": "sales@ipsol-intl.com", "follow_up_days": "3, 7, 14, 30", "send_hour": 10,
                      "bulletin_hourly_limit": 40, "thank_you_end_user": "IPSOL Visit - Thank You - End User",
                      "thank_you_epc": "IPSOL Visit - Thank You - EPC",
                      "follow_up_prefix": "IPSOL Visit - Follow-up"}

MARKETING_SHORTCUTS = [("Customer Visit", "New Visit Report", "New"), ("Customer Visit", "Customer Visits", "List"),
                       ("Marketing Campaign", "Campaigns", "List"), ("Marketing Bulletin", "Bulletins", "List"),
                       ("Outreach Account", "Outreach (new companies)", "List"),
                       ("Marketing Settings", "Marketing Settings", "")]


def ensure_marketing():
    """Email templates, settings defaults (once) and the Marketing workspace."""
    try:
        for name, (subject, html) in MARKETING_TEMPLATES.items():
            if not frappe.db.exists("Email Template", name):
                frappe.get_doc({"doctype": "Email Template", "name": name, "subject": subject, "use_html": 1,
                                "response_html": html}).insert(ignore_permissions=True)
        if frappe.db.exists("DocType", "Marketing Settings") and not frappe.db.get_default("ipsol_marketing_defaults"):
            for field, value in MARKETING_DEFAULTS.items():
                if field == "email_account" and not frappe.db.exists("Email Account", value):
                    continue
                if field == "company" and not frappe.db.exists("Company", value):
                    continue
                if frappe.db.get_single_value("Marketing Settings", field) in (None, "", 0):
                    frappe.db.set_single_value("Marketing Settings", field, value)
            frappe.db.set_default("ipsol_marketing_defaults", "1")
    except Exception:
        frappe.log_error(title="IPSOL Comms setup step ensure_marketing failed")
    try:
        ensure_marketing_workspace()
    except Exception:
        frappe.log_error(title="IPSOL Comms setup step ensure_marketing_workspace failed")


def ensure_marketing_workspace():
    import json

    if frappe.db.exists("Workspace", "Marketing"):
        return
    blocks = [{"id": "mkt-h", "type": "header",
               "data": {"text": '<span class="h4"><b>Marketing Campaign</b></span>', "col": 12}}]
    shortcuts = []
    for i, (doctype, label, view) in enumerate(MARKETING_SHORTCUTS):
        blocks.append({"id": f"mkt-s{i}", "type": "shortcut", "data": {"shortcut_name": label, "col": 3}})
        row = {"type": "DocType", "link_to": doctype, "label": label}
        if view:
            row["doc_view"] = view
        shortcuts.append(row)
    frappe.get_doc({"doctype": "Workspace", "name": "Marketing", "label": "Marketing", "title": "Marketing",
                    "module": "IPSOL Comms", "public": 1, "icon": "share", "content": json.dumps(blocks),
                    "shortcuts": shortcuts}).insert(ignore_permissions=True)
