"""Shared permission and document helpers for internal operational records."""
import frappe


def readable(doctype, name, permission="read"):
    doc = frappe.get_doc(doctype, name)
    doc.check_permission(permission)
    return doc


def check_company(company):
    if not company:
        frappe.throw("Select a company.")
    readable("Company", company)


def company_query(field="company", user=None):
    """Return a complete SQL predicate that callers may safely parenthesize."""
    user = user or frappe.session.user
    if user == "Administrator":
        # Callers combine this with source-document permission predicates. An
        # empty string becomes invalid SQL `()` when wrapped in parentheses.
        return "1=1"
    # get_list, rather than get_all, applies Company User Permissions.
    companies = frappe.get_list("Company", pluck="name", limit_page_length=0, user=user)
    values = ",".join(frappe.db.escape(name) for name in companies)
    return f"{field} in ({values})" if values else "1=0"


def doc_company_allowed(doc, user=None, permission_type=None):
    user = user or frappe.session.user
    company = doc.get("company")
    if not company:
        return False
    return bool(frappe.has_permission("Company", "read", doc=company, user=user))


def opportunity_for(doc):
    if doc.doctype == "Opportunity":
        return doc.name
    for field in ("opportunity", "ipsol_opportunity"):
        if doc.get(field):
            return doc.get(field)
    if doc.doctype == "Sales Order":
        names = {r.get("prevdoc_docname") for r in doc.get("items", []) if r.get("prevdoc_docname")}
        opportunities = set()
        for name in names:
            qt = readable("Quotation", name)
            if qt.get("opportunity"):
                opportunities.add(qt.opportunity)
        return next(iter(opportunities)) if len(opportunities) == 1 else None
    return None


def check_user(user, company=None):
    if user in (None, "", "Guest", "Administrator") or not frappe.db.get_value("User", user, "enabled"):
        frappe.throw("Choose an enabled named user.")
    if company and not frappe.has_permission("Company", "read", doc=company, user=user):
        frappe.throw("The assigned user cannot access this company.")


def permission_error(message):
    frappe.throw(message, frappe.PermissionError)
