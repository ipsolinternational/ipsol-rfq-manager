import frappe
from frappe import _
from email.utils import parseaddr

SENDERS = {"ipsol": "proc@ipsol-intl.com", "nikeon": "proc@ngt-fzco.ae"}

def expected_sender(company):
    name = (company or "").strip().lower()
    matches = [sender for key, sender in SENDERS.items() if name.startswith(key)]
    if len(matches) != 1:
        frappe.throw(_("No RFQ sender configured for company {0}").format(company))
    return matches[0]

def require_sender(company):
    sender = expected_sender(company)
    if not frappe.db.exists("Email Account", {"email_id": sender, "enable_outgoing": 1}):
        frappe.throw(_("Enable outgoing email account {0} first").format(sender))
    return sender

def address(value):
    return parseaddr(value or "")[1].strip().lower()
