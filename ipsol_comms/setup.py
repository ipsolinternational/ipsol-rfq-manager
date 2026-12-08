"""Additive, idempotent schema setup. Never delete or modify existing fields.

The 2026-12-06 owner CSV has already been audited: Opportunity, RFQ and
Communication conversation/read fields exist. Fields are still checked at
runtime because the production schema can change between export and install.
"""

import frappe

from ipsol_comms.services.history import initialize_history

# Read-only / hidden / list settings for the case fields (applied on creation).
CASE_FIELD_PROPS = {
    "custom_case_no": dict(read_only=1, no_copy=1, in_standard_filter=1, bold=1),
    "custom_case_status": dict(read_only=1, no_copy=1, in_list_view=1, in_standard_filter=1,
                               default="New Inquiry"),
    "custom_case_status_since": dict(read_only=1, no_copy=1),
    "custom_case_reason": dict(read_only=1, no_copy=1),
    "custom_case_exit": dict(hidden=1, read_only=1, no_copy=1),
    "custom_case_exit_rank": dict(hidden=1, read_only=1, no_copy=1),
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
        ("custom_case_status", "Case Status", "Select", "New Inquiry\nUnder Review\nUnder RFQ\nQuotations Receiving\nComparison Ready\nCosting Approved\nOffer Submitted\nUnder Negotiation\nPO Received (Won)\nPurchase Ordered\nShipped / In Transit\nDelivered\nInvoiced\nClosed - Paid\nLost\nDropped / No Bid\nOn Hold\nOffer Expired", "custom_case_no"),
        ("custom_case_status_since", "Case Status Since", "Datetime", "", "custom_case_status"),
        ("custom_case_reason", "Case Reason / Note", "Small Text", "", "custom_case_status_since"),
        ("custom_case_exit", "Case Exit", "Select", "\nLost\nDropped / No Bid\nOn Hold", "custom_case_reason"),
        ("custom_case_exit_rank", "Case Exit Stage", "Int", "", "custom_case_exit"),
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
    "Communication": [
        ("company", "Company", "Link", "Company", "reference_name"),
        ("custom_deal_opportunity", "Deal Opportunity", "Link", "Opportunity", "reference_name"),
        ("custom_rfq_supplier", "RFQ Supplier", "Link", "Supplier", "custom_deal_opportunity"),
        ("custom_customer_read", "Customer Read (Legacy Team Flag)", "Check", "", "custom_rfq_supplier"),
        ("custom_rfq_read", "RFQ Read (Legacy Team Flag)", "Check", "", "custom_customer_read"),
    ],
    "Supplier": [
        ("custom_ipsol_additional_groups", "Additional Supplier Groups", "Table", "IPSOL Supplier Group Row", "supplier_group"),
        ("custom_ipsol_business_classification", "Industrial Business Classification", "Select", "\nManufacturer\nTrader\nStockist\nManufacturer & Trader", "custom_ipsol_additional_groups"),
        ("custom_ipsol_verification", "Supplier Verification", "Select", "Unverified\nVerified\nPreferred\nBlocked", "custom_ipsol_business_classification"),
        ("custom_ipsol_capability_notes", "Product Capability Notes", "Small Text", "", "custom_ipsol_verification"),
        ("custom_ipsol_email_health", "Email Health", "Select", "Unknown\nValid\nPermanent Reject\nNeeds Review", "custom_ipsol_capability_notes"),
        ("custom_ipsol_do_not_contact", "Do Not Contact / Block RFQs", "Check", "", "custom_ipsol_email_health"),
    ],
    "Email Account": [
        ("company", "Company", "Link", "Company", "email_id"),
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


def after_migrate():
    ensure_fields()
    enable_company_sharing_once()
    ensure_opportunity_mailbox_field()
    ensure_unread_filters()
    seed_settings()
    initialize_history()
    ensure_case_setup()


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
                 ensure_trade_file_dimension, assign_case_numbers_once, initialize_case_status_once):
        try:
            step()
        except Exception:
            frappe.log_error(title=f"IPSOL Comms setup step {step.__name__} failed")
