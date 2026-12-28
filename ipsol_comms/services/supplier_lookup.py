"""Supplier lookups done by the user's own computer (IPSOL Email Finder app).

Flow: an "IPSOL Supplier Lookup" (group, countries, how many) is created in ERPNext
(by a user or by Claude). The desktop app polls `next_request`, searches its local
master list, visits the websites, and sends back only suppliers that have an email
through `upload`. Then `finish` stores the result. The full supplier list never has
to live in ERPNext, which keeps the database small.
"""

import re

import frappe
from frappe.utils import now, validate_email_address

ROLES = ("System Manager", "Purchase Manager", "Purchase User", "Sales Manager")
SECONDARY_FIELDS = tuple(f"custom_ipsol_secondary_group_{i}" for i in range(1, 6))


STALE_MINUTES = 45


def _allowed():
    if not set(ROLES) & set(frappe.get_roles()):
        frappe.throw("Not permitted", frappe.PermissionError)


def domain_of(url):
    """Pure: 'https://www.Acme.com/x' -> 'acme.com'."""
    d = re.sub(r"^https?://", "", (url or "").strip().lower()).split("/")[0].split(":")[0]
    return d[4:] if d.startswith("www.") else d


def clean_row(r, groups, countries):
    """Pure: validates one uploaded supplier dict; returns (row, problem)."""
    name = " ".join((r.get("supplier_name") or "").split())[:120].strip()
    email = (r.get("email") or "").strip().lower()
    primary = (r.get("primary_group") or "").strip()
    if not name or not email or "@" not in email:
        return None, "missing name or email"
    if primary not in groups:
        return None, f"unknown group {primary!r}"
    seconds = []
    for g in r.get("secondary_groups") or []:
        g = (g or "").strip()
        if g in groups and g != primary and g not in seconds:
            seconds.append(g)
    country = (r.get("country") or "").strip()
    return {"supplier_name": name, "email": email, "primary": primary, "secondary": seconds[:5],
            "country": country if country in countries else None,
            "website": (r.get("website") or "").strip()[:140]}, None


@frappe.whitelist()
def next_request(worker=None):
    """The oldest waiting lookup, marked Running for this computer (or None)."""
    _allowed()
    name = frappe.db.get_value("IPSOL Supplier Lookup", {"status": "Requested"}, "name", order_by="creation asc")
    if not name:
        from frappe.utils import add_to_date
        # a request left "Running" by a closed / hung window, silent for STALE_MINUTES, is taken again
        name = frappe.db.get_value("IPSOL Supplier Lookup",
            {"status": "Running", "modified": ["<", add_to_date(now(), minutes=-STALE_MINUTES)]}, "name",
            order_by="creation asc")
    if not name:
        return None
    doc = frappe.get_doc("IPSOL Supplier Lookup", name)
    doc.db_set({"status": "Running", "worker": (worker or "")[:140], "message": f"Started {now()}"}, commit=True)
    return {"name": doc.name, "supplier_group": doc.supplier_group, "wanted": doc.wanted or 100,
            "countries": [c.strip() for c in (doc.countries or "").split(",") if c.strip()],
            "keywords": doc.keywords or "", "include_unknown_country": doc.get("include_unknown_country") or 0}


@frappe.whitelist()
def known_domains(domains, lookup=None):
    """Which of these website domains already belong to a supplier with an RFQ email."""
    _allowed()
    if lookup and frappe.db.exists("IPSOL Supplier Lookup", lookup):     # heartbeat once per batch of sites
        frappe.db.set_value("IPSOL Supplier Lookup", lookup, "message", f"Working - checking websites {now()}")
    wanted = {domain_of(d) for d in frappe.parse_json(domains) or [] if d}
    if not wanted:
        return []
    found = set()
    for d in wanted:
        if frappe.db.sql("""select 1 from `tabSupplier` where website like %s
                            and ifnull(custom_ipsol_rfq_email,'')!='' limit 1""", (f"%{d}%",)):
            found.add(d)
    return sorted(found)


@frappe.whitelist()
def upload(suppliers, lookup=None):
    """Create (or complete) suppliers found by the desktop app. Returns names used."""
    _allowed()
    if lookup and frappe.db.exists("IPSOL Supplier Lookup", lookup):     # heartbeat: still working
        frappe.db.set_value("IPSOL Supplier Lookup", lookup, "message", f"Working - last upload {now()}")
    rows = frappe.parse_json(suppliers) or []
    groups = set(frappe.get_all("Supplier Group", pluck="name"))
    countries = set(frappe.get_all("Country", pluck="name"))
    out, problems = [], []
    for raw in rows[:500]:
        frappe.db.savepoint("ipsol_upload_row")
        try:
            item = _upload_one(raw, groups, countries, problems)
        except Exception as exc:                     # one bad row never stops the batch
            frappe.db.rollback(save_point="ipsol_upload_row")
            problems.append(f"{raw.get('supplier_name')}: {str(exc)[:120]}")
            continue
        if item:
            out.append(item)
    frappe.db.commit()
    return {"suppliers": out, "problems": problems[:50]}


def _upload_one(raw, groups, countries, problems):
    r, problem = clean_row(raw, groups, countries)
    if problem:
        problems.append(f"{raw.get('supplier_name')}: {problem}")
        return None
    try:
        validate_email_address(r["email"], throw=True)
    except Exception:
        problems.append(f"{r['supplier_name']}: bad email")
        return None
    dom = domain_of(r["website"])
    name = frappe.db.get_value("Supplier", {"supplier_name": r["supplier_name"]}, "name")
    if not name and dom:
        name = frappe.db.get_value("Supplier", {"website": ["like", f"%{dom}%"]}, "name")
    if name:
        doc = frappe.get_doc("Supplier", name)
        if not doc.get("custom_ipsol_rfq_email"):
            doc.custom_ipsol_rfq_email = r["email"]
        have = {doc.supplier_group} | {doc.get(f) for f in SECONDARY_FIELDS}
        free = [f for f in SECONDARY_FIELDS if not doc.get(f)]
        for g in [r["primary"]] + r["secondary"]:
            if g not in have and free:
                doc.set(free.pop(0), g)
                have.add(g)
        doc.save(ignore_permissions=True)
        return {"supplier": doc.name, "email": doc.custom_ipsol_rfq_email, "new": 0}
    doc = frappe.new_doc("Supplier")
    doc.update({"supplier_name": r["supplier_name"], "supplier_group": r["primary"], "supplier_type": "Company",
                "country": r["country"], "website": r["website"] or None, "custom_ipsol_rfq_email": r["email"],
                "custom_ipsol_verification": "Unverified", "custom_ipsol_email_health": "Unknown"})
    for f, g in zip(SECONDARY_FIELDS, r["secondary"]):
        doc.set(f, g)
    doc.insert(ignore_permissions=True)
    if not r["country"] and doc.get("country"):
        # ERPNext fills the system default country (Pakistan) into an empty field;
        # an unknown country must stay empty, not become Pakistan
        doc.db_set("country", None, update_modified=False)
    return {"supplier": doc.name, "email": r["email"], "new": 1}



def candidate_lines(rows):
    """Pure: companies without a website email -> 'name | website | country | groups' lines."""
    out = []
    for r in rows or []:
        name = " ".join((r.get("supplier_name") or "").split())
        if name and r.get("website"):
            groups = [r.get("primary_group") or ""] + list(r.get("secondary_groups") or [])
            out.append(" | ".join([name, r["website"].strip(), (r.get("country") or "").strip(),
                                   "; ".join(g for g in groups if g)]))
    return out[:500]


def parse_candidates(text):
    """Pure: inverse of candidate_lines."""
    rows = []
    for line in (text or "").splitlines():
        parts = [p.strip() for p in line.split(" | ")]
        if len(parts) >= 2 and parts[0] and parts[1]:
            groups = [g for g in (parts[3] if len(parts) > 3 else "").split("; ") if g]
            rows.append({"supplier_name": parts[0], "website": parts[1],
                         "country": parts[2] if len(parts) > 2 else "",
                         "primary_group": groups[0] if groups else "", "secondary_groups": groups[1:]})
    return rows


@frappe.whitelist()
def finish(lookup, suppliers=None, sites_checked=0, message=None, failed=0, no_email=None):
    _allowed()
    names = [s for s in (frappe.parse_json(suppliers) or []) if s]
    lines = candidate_lines(frappe.parse_json(no_email) or [])
    doc = frappe.get_doc("IPSOL Supplier Lookup", lookup)
    values = {"status": "Failed" if int(failed or 0) and not lines else "Done", "suppliers_added": len(names),
              "sites_checked": int(sites_checked or 0), "result_suppliers": "\n".join(names),
              "message": (message or f"Finished {now()}")[:500]}
    if lines:
        values.update(apollo_status="Awaiting Approval", apollo_count=len(lines), apollo_candidates="\n".join(lines))
    doc.db_set(values, commit=True)
    return doc.name


@frappe.whitelist()
def next_apollo(worker=None):
    """The oldest lookup whose Apollo search the user approved, marked Running."""
    _allowed()
    name = frappe.db.get_value("IPSOL Supplier Lookup", {"apollo_status": "Approved"}, "name", order_by="modified asc")
    if not name:
        return None
    doc = frappe.get_doc("IPSOL Supplier Lookup", name)
    doc.db_set({"apollo_status": "Running", "worker": (worker or "")[:140]}, commit=True)
    return {"name": doc.name, "supplier_group": doc.supplier_group, "companies": parse_candidates(doc.apollo_candidates)}


@frappe.whitelist()
def finish_apollo(lookup, suppliers=None, message=None):
    _allowed()
    names = [s for s in (frappe.parse_json(suppliers) or []) if s]
    doc = frappe.get_doc("IPSOL Supplier Lookup", lookup)
    old = [n for n in (doc.result_suppliers or "").splitlines() if n]
    doc.db_set({"apollo_status": "Done", "apollo_found": len(names),
                "suppliers_added": len(set(old) | set(names)),
                "result_suppliers": "\n".join(dict.fromkeys(old + names)),
                "message": ((doc.message or "") + f"\nApollo: {message or len(names)}")[:500]}, commit=True)
    return doc.name
