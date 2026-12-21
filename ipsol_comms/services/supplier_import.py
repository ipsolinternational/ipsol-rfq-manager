"""Bulk supplier import (hundreds of thousands of rows) for IPSOL Supplier Import.

File columns: supplier_name, website, country, supplier_group (or primary_group),
secondary_group_1 .. secondary_group_5 and/or additional_groups ("a; b; c"), optional email.
Each supplier is named by its supplier name (Buying Settings), gets the primary group, up to 10
additional groups, country, website and verification "Unverified". Rows whose supplier already
exists are skipped, so an interrupted import is finished by simply running it again.
"""

import csv
import gzip
import io

import frappe
from frappe.utils import now

SETTINGS = "IPSOL Supplier Import"
BATCH = 1000


def parse_rows(content):
    """Pure: bytes (csv or gzip csv) -> list of dicts with clean values."""
    if content[:2] == b"\x1f\x8b":
        content = gzip.decompress(content)
    text = content.decode("utf-8-sig")
    rows = []
    for r in csv.DictReader(io.StringIO(text)):
        name = " ".join((r.get("supplier_name") or "").split())[:140]
        if not name:
            continue
        extra = [(r.get(f"secondary_group_{i}") or "").strip() for i in range(1, 6)]
        extra += [g.strip() for g in (r.get("additional_groups") or "").split(";")]
        email = (r.get("email") or r.get("best_email") or r.get("rfq_email") or "").strip().lower()
        rows.append({"supplier_name": name, "website": (r.get("website") or "").strip()[:140],
                     "country": (r.get("country") or "").strip(),
                     "supplier_group": (r.get("supplier_group") or r.get("primary_group") or "").strip(),
                     "additional_groups": [g for g in dict.fromkeys(extra) if g][:10],
                     "email": email if "@" in email else ""})
    return rows


def check_rows(rows, groups, countries):
    """Pure: returns (problems list, counts)."""
    problems = []
    for i, r in enumerate(rows, start=2):
        if r["supplier_group"] not in groups:
            problems.append(f"row {i}: unknown supplier group '{r['supplier_group']}'")
        bad = [g for g in r["additional_groups"] if g not in groups]
        if bad:
            problems.append(f"row {i}: unknown additional group {bad}")
        if r["country"] and r["country"] not in countries:
            problems.append(f"row {i}: unknown country '{r['country']}'")
        if len(problems) >= 50:
            break
    return problems


def _load():
    doc = frappe.get_single(SETTINGS)
    if not doc.import_file:
        frappe.throw("Attach the supplier file and save first.")
    content = frappe.get_doc("File", {"file_url": doc.import_file}).get_content()
    if isinstance(content, str):
        content = content.encode("utf-8")
    return doc, parse_rows(content)


def _refs():
    groups = set(frappe.get_all("Supplier Group", filters={"is_group": 0}, pluck="name"))
    groups |= set(frappe.get_all("Supplier Group", pluck="name"))
    countries = set(frappe.get_all("Country", pluck="name"))
    return groups, countries


@frappe.whitelist()
def check():
    frappe.only_for("System Manager")
    doc, rows = _load()
    groups, countries = _refs()
    problems = check_rows(rows, groups, countries)
    existing = set(frappe.get_all("Supplier", pluck="name"))
    new = sum(1 for r in rows if r["supplier_name"] not in existing)
    text = (f"Rows in file: {len(rows):,}\nAlready in ERPNext (will be skipped): {len(rows) - new:,}\n"
            f"New suppliers to create: {new:,}\n")
    text += ("\nProblems:\n" + "\n".join(problems)) if problems else "\nNo problems found. Ready to import."
    doc.db_set("last_result", text)
    return {"text": text, "errors": len(problems)}


@frappe.whitelist()
def start():
    frappe.only_for("System Manager")
    doc = frappe.get_single(SETTINGS)
    if (doc.status or "").startswith("Running"):
        frappe.throw("An import is already running.")
    doc.db_set("status", "Queued")
    frappe.enqueue("ipsol_comms.services.supplier_import.run", queue="long", timeout=6 * 3600,
                   job_id="ipsol_supplier_import", deduplicate=True)
    return "queued"


def run():
    doc, rows = _load()
    groups, countries = _refs()
    existing = {n.lower() for n in frappe.get_all("Supplier", pluck="name")}
    made = skipped = bad = 0
    stamp = now()
    for start_at in range(0, len(rows), BATCH):
        for r in rows[start_at:start_at + BATCH]:
            if r["supplier_name"].lower() in existing:
                skipped += 1
                continue
            if r["supplier_group"] not in groups:
                bad += 1
                continue
            sup = frappe.new_doc("Supplier")
            sup.update({"supplier_name": r["supplier_name"], "supplier_group": r["supplier_group"],
                        "supplier_type": "Company", "country": r["country"] if r["country"] in countries else None,
                        "website": r["website"] or None, "custom_ipsol_verification": "Unverified",
                        "custom_ipsol_email_health": "Unknown"})
            extra = [g for g in r["additional_groups"] if g in groups and g != r["supplier_group"]]
            for g in extra:
                sup.append("custom_ipsol_additional_groups", {"supplier_group": g})
            for i, g in enumerate(extra[:5], start=1):
                if sup.meta.get_field(f"custom_ipsol_secondary_group_{i}"):
                    sup.set(f"custom_ipsol_secondary_group_{i}", g)
            if r.get("email") and sup.meta.get_field("custom_ipsol_rfq_email"):
                sup.custom_ipsol_rfq_email = r["email"]
            sup.name = r["supplier_name"]
            sup.owner = sup.modified_by = "Administrator"
            sup.creation = sup.modified = stamp
            sup.set_parent_in_children()
            sup.db_insert()
            for child in sup.get("custom_ipsol_additional_groups"):
                child.db_insert()
            if r.get("email"):
                from ipsol_comms.services.suppliers import ensure_rfq_contact
                ensure_rfq_contact(sup)
            existing.add(r["supplier_name"].lower())
            made += 1
        frappe.db.commit()
        doc.db_set("status", f"Running: {start_at + BATCH:,} of {len(rows):,} rows done "
                             f"({made:,} created, {skipped:,} skipped)", commit=True)
    text = (f"Finished {now()}\nRows: {len(rows):,}\nCreated: {made:,}\nSkipped (already there): {skipped:,}\n"
            f"Skipped (unknown group): {bad:,}")
    doc.db_set("status", "Finished", commit=True)
    doc.db_set("last_result", text, commit=True)
    frappe.clear_cache(doctype="Supplier")
