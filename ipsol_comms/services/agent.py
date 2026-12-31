"""Questions, checks and approvals for Ahmad (IPSOL Agent Question), raised by the server itself."""

import frappe

DEFAULT_FOR = "ahmad.ali@ipsol-intl.com"


def ask(subject, question, kind="Check", case=None, reference_doctype=None, reference_name=None,
        suggested_answer=None, assigned_to=None):
    """Create one question unless the same one already exists for this case. Returns its name or None."""
    if not frappe.db.table_exists("IPSOL Agent Question"):
        return None
    subject = (subject or "")[:140]
    filters = {"subject": subject}
    if case:
        filters["case"] = case
    if frappe.db.exists("IPSOL Agent Question", filters):
        return None
    doc = frappe.get_doc({"doctype": "IPSOL Agent Question", "kind": kind, "subject": subject,
                          "question": question, "suggested_answer": suggested_answer, "case": case,
                          "reference_doctype": reference_doctype, "reference_name": reference_name,
                          "assigned_to": assigned_to or DEFAULT_FOR})
    doc.insert(ignore_permissions=True)
    return doc.name
