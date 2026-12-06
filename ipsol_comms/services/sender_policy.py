"""Company-specific outgoing mailbox policy; no Frappe imports for unit tests.

NIKEON and IPSOL must each use their own dedicated procurement mailbox
for RFQ invitations, replies, forwards and reminders.
"""

NIKEON_PROCUREMENT_SENDER = "proc@ngt-fzco.ae"
IPSOL_PROCUREMENT_SENDER = "proc@ipsol-intl.com"


def nikeon_company(company_name, abbreviation=None):
    name = str(company_name or "").strip().casefold()
    abbr = str(abbreviation or "").strip().casefold()
    return "nikeon" in name or abbr == "ngt"


def ipsol_company(company_name, abbreviation=None):
    name = str(company_name or "").strip().casefold()
    abbr = str(abbreviation or "").strip().casefold()
    return "ipsol" in name or abbr in ("ipsol", "ips")


def required_rfq_sender(company_name, abbreviation=None):
    if nikeon_company(company_name, abbreviation):
        return NIKEON_PROCUREMENT_SENDER
    if ipsol_company(company_name, abbreviation):
        return IPSOL_PROCUREMENT_SENDER
    return None


def sender_allowed(company_name, abbreviation, address):
    required = required_rfq_sender(company_name, abbreviation)
    return not required or (str(address or "").strip().lower() == required)
