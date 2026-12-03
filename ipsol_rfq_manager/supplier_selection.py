import frappe
from frappe.utils import validate_email_address
from ipsol_rfq_manager.classification import FIELDS
from ipsol_rfq_manager.rejections import blocked

@frappe.whitelist()
def get_suppliers(group=None, groups=None, verification=None, valid_only=0, country=None, supplier_type=None, countries=None):
    if not (frappe.has_permission("Request for Quotation", "create") or
            frappe.has_permission("Request for Quotation", "write")):
        frappe.throw("Not permitted", frappe.PermissionError)
    groups = frappe.parse_json(groups) if groups else [group]
    if not isinstance(groups, list) or not groups or len(groups) > 10:
        frappe.throw("Select 1 to 10 supplier groups.")
    filters = {"disabled": 0, "prevent_rfqs": 0, "ipsol_verification": ["!=", "Blocked"]}
    if verification and verification != "All":
        if verification not in ("Unverified", "Verified", "Preferred", "Under Review"):
            frappe.throw("Invalid verification filter.")
        filters["ipsol_verification"] = verification
    if supplier_type:
        filters["supplier_type"] = supplier_type
    countries = frappe.parse_json(countries) if countries else ([country] if country else [])
    if not isinstance(countries, list) or len(countries) > 20:
        frappe.throw('Select up to 20 countries.')
    if countries:
        if not frappe.get_meta("Supplier").has_field("country"):
            frappe.throw("Supplier country field is not configured.")
        filters["country"] = ["in", countries]
    suppliers = frappe.get_list("Supplier", filters=filters, or_filters=[["Supplier", f, "in", groups] for f in ("supplier_group", *FIELDS)], fields=["name", "supplier_name", "supplier_primary_contact", "email_id"],
        order_by="name asc", limit_page_length=0)
    names = [s.name for s in suppliers]
    links = frappe.get_all("Dynamic Link", filters={
        "link_doctype": "Supplier", "link_name": ["in", names],
        "parenttype": "Contact"
    }, fields=["parent", "link_name"]) if names else []
    ids = list({l.parent for l in links} | {s.supplier_primary_contact for s in suppliers if s.supplier_primary_contact})
    contacts = frappe.get_list("Contact", filters={"name": ["in", ids]},
        fields=["name", "email_id", "is_primary_contact"], limit_page_length=0) if ids else []
    by_id = {c.name: c for c in contacts}
    linked = {}
    for link in links:
        if link.parent in by_id:
            linked.setdefault(link.link_name, []).append(by_id[link.parent])
    result = []
    for s in suppliers:
        candidates = sorted(linked.get(s.name, []), key=lambda c: (-int(c.is_primary_contact or 0), c.name))
        primary = by_id.get(s.supplier_primary_contact)
        contact = primary or next(iter(candidates), None)
        email = (s.email_id or (contact.email_id if contact else "") or "").strip()
        if not email:
            contact = next((c for c in candidates if c.email_id), contact)
            email = (contact.email_id if contact else "") or ""
        if blocked(email):
            continue
        result.append(dict(supplier=s.name, supplier_name=s.supplier_name,
            contact=contact.name if contact else None, email_id=email,
            send_email=int(bool(email and validate_email_address(email, throw=False)))))
    return [r for r in result if r['send_email']] if int(valid_only or 0) else result
