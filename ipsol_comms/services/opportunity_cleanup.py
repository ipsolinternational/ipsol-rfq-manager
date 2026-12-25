"""Deleting an Opportunity (e.g. a duplicate) removes everything that belongs to it.

Runs as the Opportunity's on_trash hook, so the normal Delete button (form and
list bulk delete) works. Frappe checks links only after on_trash, and the whole
delete is one transaction: if anything fails, nothing is deleted.

Removed with the inquiry: its emails (unless an email also belongs to another
inquiry / RFQ, then it is kept there), conversation links, read marks, queued
email deliveries, to-dos, comments, attachments, its draft or cancelled RFQs,
supplier quotations, costing / landed cost sheets and quotations (submitted
RFQs, supplier quotations and quotations are cancelled first), and the case
number (Trade File).

Blocked: a submitted order, invoice, payment, journal or other accounting
document on the case. Those must be cancelled first, so the accounts never
lose their case reference silently.
"""

import frappe

OPP = "Opportunity"
# deleted with the inquiry, in this order (each may link to the next ones)
OWNED = ("Quotation", "Costing Sheet", "Landed Cost Sheet", "Supplier Quotation", "Request for Quotation")
# submitted ones block the delete
BLOCKING = ("Sales Order", "Purchase Order", "Delivery Note", "Sales Invoice", "Purchase Invoice",
            "Payment Entry", "Journal Entry", "Indent Order", "Letter of Credit", "CAD Collection",
            "Advance Payment", "Shipment File", "Expense Entry", "Quick Payment")


def _exists(doctype):
    return frappe.db.exists("DocType", doctype)


def _has(doctype, field):
    return frappe.get_meta(doctype).has_field(field)


def _by_case(doctype, opp, case_no, docstatus=None):
    names = set()
    filters = {} if docstatus is None else {"docstatus": docstatus}
    if _has(doctype, "opportunity"):
        names |= set(frappe.get_all(doctype, filters=dict(filters, opportunity=opp), pluck="name",
                                    limit_page_length=0))
    if case_no and _has(doctype, "trade_file"):
        names |= set(frappe.get_all(doctype, filters=dict(filters, trade_file=case_no), pluck="name",
                                    limit_page_length=0))
    return names


def owned_documents(opp, case_no):
    """{doctype: set(names)} of the documents deleted with the inquiry."""
    out = {dt: (_by_case(dt, opp, case_no) if _exists(dt) else set()) for dt in OWNED}
    if out["Request for Quotation"]:
        out["Supplier Quotation"] |= set(frappe.get_all(
            "Supplier Quotation Item", filters={"request_for_quotation": ["in", list(out["Request for Quotation"])],
                                                "parenttype": "Supplier Quotation"},
            pluck="parent", limit_page_length=0))
    return out


def blockers(opp, case_no):
    """Submitted accounting / order documents that must be cancelled first."""
    found = []
    for dt in BLOCKING:
        if _exists(dt):
            found += [(dt, n) for n in sorted(_by_case(dt, opp, case_no, docstatus=1))]
    if case_no and frappe.db.exists("GL Entry", {"trade_file": case_no, "is_cancelled": 0}):
        vouchers = frappe.get_all("GL Entry", filters={"trade_file": case_no, "is_cancelled": 0},
                                  fields=["voucher_type", "voucher_no"], distinct=True, limit_page_length=20)
        for v in vouchers:
            if (v.voucher_type, v.voucher_no) not in found:
                found.append((v.voucher_type, v.voucher_no))
    return found


@frappe.whitelist()
def deletion_preview(opportunity):
    """What a delete of this inquiry will remove (shown before the user confirms)."""
    doc = frappe.get_doc(OPP, opportunity)
    doc.check_permission("delete")
    case_no = doc.get("custom_case_no")
    owned = owned_documents(doc.name, case_no)
    comms, kept = _emails(doc.name, owned)
    return {"case_no": case_no, "documents": {dt: sorted(n) for dt, n in owned.items() if n},
            "emails": len(comms), "emails_kept": len(kept),
            "blockers": [f"{dt} {name}" for dt, name in blockers(doc.name, case_no)]}


def _scopes(owned, opp):
    scopes = {(OPP, opp)}
    for dt, names in owned.items():
        scopes |= {(dt, n) for n in names}
    return scopes


def _emails(opp, owned):
    """(to delete, to keep) Communication names: kept when the email also belongs elsewhere."""
    scopes = _scopes(owned, opp)
    names = set()
    for dt, docnames in [(OPP, {opp})] + list(owned.items()):
        if not docnames:
            continue
        names |= set(frappe.get_all("Communication", filters={"reference_doctype": dt,
                                                              "reference_name": ["in", list(docnames)]},
                                    pluck="name", limit_page_length=0))
        names |= set(frappe.get_all("Communication Link", filters={"link_doctype": dt,
                                                                   "link_name": ["in", list(docnames)],
                                                                   "parenttype": "Communication"},
                                    pluck="parent", limit_page_length=0))
        if _exists("IPSOL Conversation Link"):
            names |= set(frappe.get_all("IPSOL Conversation Link", filters={"scope_doctype": dt,
                                                                            "scope_name": ["in", list(docnames)]},
                                        pluck="communication", limit_page_length=0))
    if _has("Communication", "custom_deal_opportunity"):
        names |= set(frappe.get_all("Communication", filters={"custom_deal_opportunity": opp}, pluck="name",
                                    limit_page_length=0))
    names.discard(None)
    delete, keep = set(), {}
    for name in names:
        other = None
        if _exists("IPSOL Conversation Link"):
            for row in frappe.get_all("IPSOL Conversation Link", filters={"communication": name},
                                      fields=["scope_doctype", "scope_name"], limit_page_length=0):
                if (row.scope_doctype, row.scope_name) not in scopes and \
                        frappe.db.exists(row.scope_doctype, row.scope_name):
                    other = (row.scope_doctype, row.scope_name)
                    break
        if not other:
            for row in frappe.get_all("Communication Link", filters={"parent": name, "parenttype": "Communication"},
                                      fields=["link_doctype", "link_name"], limit_page_length=0):
                if (row.link_doctype, row.link_name) not in scopes and row.link_doctype in (OPP, *OWNED) \
                        and frappe.db.exists(row.link_doctype, row.link_name):
                    other = (row.link_doctype, row.link_name)
                    break
        if other:
            keep[name] = other
        else:
            delete.add(name)
    return delete, keep


def _delete(doctype, name):
    if frappe.db.exists(doctype, name):
        frappe.delete_doc(doctype, name, ignore_permissions=True, force=True, delete_permanently=True)


def _remove_owned(owned):
    for dt in OWNED:
        for name in sorted(owned.get(dt) or []):
            if not frappe.db.exists(dt, name):
                continue
            doc = frappe.get_doc(dt, name)
            if doc.docstatus == 1:
                doc.flags.ignore_permissions = True
                doc.flags.ignore_links = True
                doc.cancel()
            _delete(dt, name)


def _scope_rows(scopes):
    for dt, name in scopes:
        for table in ("IPSOL Conversation Link", "IPSOL Email Seen"):
            if _exists(table):
                frappe.db.delete(table, {"scope_doctype": dt, "scope_name": name})
        if _exists("IPSOL Email Delivery"):
            frappe.db.delete("IPSOL Email Delivery", {"reference_doctype": dt, "reference_name": name})
            if dt == "Request for Quotation":
                frappe.db.delete("IPSOL Email Delivery", {"rfq": name})
        frappe.db.delete("ToDo", {"reference_type": dt, "reference_name": name})
        frappe.db.delete("Comment", {"reference_doctype": dt, "reference_name": name})
        for f in frappe.get_all("File", filters={"attached_to_doctype": dt, "attached_to_name": name},
                                pluck="name", limit_page_length=0):
            _delete("File", f)


def _clear_links(opp, case_no):
    """Other documents that point at the inquiry or its case keep existing without the link."""
    fields = frappe.get_all("DocField", filters={"fieldtype": "Link", "options": OPP}, fields=["parent", "fieldname"],
                            limit_page_length=0)
    fields += frappe.get_all("Custom Field", filters={"fieldtype": "Link", "options": OPP},
                             fields=["dt as parent", "fieldname"], limit_page_length=0)
    for row in fields:
        if row.parent == OPP and row.fieldname not in ("custom_linked_inquiry",):
            continue
        meta = frappe.get_meta(row.parent)
        if meta.issingle or getattr(meta, "is_virtual", 0):
            continue
        frappe.db.sql(f"update `tab{row.parent}` set `{row.fieldname}`=NULL where `{row.fieldname}`=%s", opp)


def _trade_file(opp, case_no):
    if not case_no or not frappe.db.exists("Trade File", case_no):
        return
    still_used = frappe.db.exists("GL Entry", {"trade_file": case_no})
    if not still_used:
        for row in frappe.get_all("Custom Field", filters={"fieldname": "trade_file", "fieldtype": "Link"},
                                  pluck="dt", limit_page_length=0):
            meta = frappe.get_meta(row)
            if meta.istable or meta.issingle:
                continue
            if frappe.db.exists(row, {"trade_file": case_no}):
                still_used = True
                break
    if still_used:
        # cancelled accounting entries still carry the case number: keep the number, drop the inquiry
        frappe.db.set_value("Trade File", case_no, {"opportunity": None, "case_status": "Deleted Inquiry"},
                            update_modified=False)
    else:
        _delete("Trade File", case_no)


CASE_LOG = "IPSOL Case Status Log"


def _case_history(opp, scopes):
    """The case history rows point (Dynamic Link) at the inquiry itself and its RFQs, so Frappe's
    link check would refuse every delete. Drop the inquiry's own rows, and clear the source of rows
    elsewhere that point at a document being deleted."""
    if not _exists(CASE_LOG):
        return
    frappe.db.delete(CASE_LOG, {"parent": opp, "parenttype": OPP})
    for dt, name in scopes:
        frappe.db.sql(f"update `tab{CASE_LOG}` set source_doctype=NULL, source_name=NULL "
                      "where source_doctype=%s and source_name=%s", (dt, name))


def on_trash(doc, method=None):
    """Opportunity on_trash: remove everything that belongs to the inquiry."""
    case_no = doc.get("custom_case_no")
    found = blockers(doc.name, case_no)
    if found:
        frappe.throw("This inquiry cannot be deleted while these submitted documents exist. Cancel them first:<br>"
                     + "<br>".join(f"{dt} {name}" for dt, name in found), title="Cancel these first")
    owned = owned_documents(doc.name, case_no)
    delete, keep = _emails(doc.name, owned)
    scopes = _scopes(owned, doc.name)
    _case_history(doc.name, scopes)
    if doc.meta.has_field("custom_case_history"):
        doc.set("custom_case_history", [])
    _remove_owned(owned)
    for name, (dt, docname) in keep.items():
        comm = frappe.db.get_value("Communication", name, ["reference_doctype", "reference_name"], as_dict=True)
        if comm and (comm.reference_doctype, comm.reference_name) in scopes:
            frappe.db.set_value("Communication", name, {"reference_doctype": dt, "reference_name": docname},
                                update_modified=False)
        for sdt, sname in scopes:
            frappe.db.delete("Communication Link", {"parent": name, "link_doctype": sdt, "link_name": sname})
    for name in delete:
        if _exists("IPSOL Conversation Link"):
            frappe.db.delete("IPSOL Conversation Link", {"communication": name})
        if _exists("IPSOL Email Seen"):
            frappe.db.delete("IPSOL Email Seen", {"communication": name})
        _delete("Communication", name)
    _scope_rows(scopes)
    _clear_links(doc.name, case_no)
    _trade_file(doc.name, case_no)
