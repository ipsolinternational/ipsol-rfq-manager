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


# Ahmad, 1-Jan-2027: local sales are very limited, so every emailed inquiry,
# whichever mailbox it reached (IPSOL or NIKEON), is quoted by NIKEON in USD.
INQUIRY_COMPANY = "NIKEON GENERAL TRADING - FZCO"
INQUIRY_CURRENCY = ("USD", 3.6725)


def set_company_from_mailbox(doc, method=None):
    """before_insert: an emailed inquiry is a NIKEON case (USD)."""
    if not doc.get(RECEIVED_VIA):
        return
    if not frappe.db.exists("Company", INQUIRY_COMPANY):
        company = company_for_mailbox(doc.get(RECEIVED_VIA))
        if company and company != doc.get("company"):
            doc.company = company
        return
    doc.company = INQUIRY_COMPANY
    doc.currency, doc.conversion_rate = INQUIRY_CURRENCY
