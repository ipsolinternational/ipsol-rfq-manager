"""Opportunity intake from the company CRM mailboxes.

ERPNext creates a blank Opportunity for a new email in an "append to
Opportunity" mailbox. A blank document takes the system's default company,
so every inquiry became an IPSOL Opportunity, including mail sent to
crm@ngt-fzco.ae.

Frappe copies the receiving Email Account into the DocType's
``recipient_account_field`` when it creates that document. setup.py points
that property at ``custom_ipsol_received_via``; this hook then takes the
company from the mailbox (Email Account.company) before the first save.
"""

import frappe

RECEIVED_VIA = "custom_ipsol_received_via"


def company_for_mailbox(email_account):
    if not email_account:
        return None
    return frappe.db.get_value("Email Account", email_account, "company") or None


def set_company_from_mailbox(doc, method=None):
    """before_insert: an emailed inquiry belongs to the company of its mailbox."""
    company = company_for_mailbox(doc.get(RECEIVED_VIA))
    if not company or company == doc.get("company"):
        return
    doc.company = company
    # The blank document also took the default company's currency (PKR).
    currency = frappe.get_cached_value("Company", company, "default_currency")
    if currency:
        doc.currency = currency
        doc.conversion_rate = 1
