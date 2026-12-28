"""Readable item descriptions on new documents.

Old-style specifications ("a | b | c", "a; b; c; d") are rewritten in the
readable layout (bold labels, ▸ section headings, one bullet per spec) while
a document is a draft, so the standard print formats (RFQ, PO ...) and the
emails show them cleanly. Every value is kept.

Sales documents of a company that files with FBR are left alone: the FBR app
sends the stored description as productDescription, so those documents are
only laid out at print time (IPSOL print formats)."""

import frappe

from ipsol_comms.services.print_utils import description_items, is_structured, render_items

ALWAYS = {"Request for Quotation", "Supplier Quotation", "Purchase Order", "Material Request"}
SALES = {"Quotation", "Sales Order"}


def tidy_text(description, item_name=None):
    """The readable version, or None when nothing would change."""
    if not description or is_structured(description):
        return None
    items = description_items(description, item_name)
    if not any(kind in ("li", "h") for kind, _ in items):
        return None                     # a plain line or two: leave as written
    return render_items(items) or None


def _files_with_fbr(company):
    """FBR e-invoicing is Pakistan only (IPSOL); NIKEON (UAE) does not file."""
    if not company:
        return True
    return (frappe.db.get_value("Company", company, "country") or "Pakistan") == "Pakistan"


def tidy_descriptions(doc, method=None):
    if doc.docstatus != 0:
        return
    if doc.doctype in SALES and _files_with_fbr(doc.get("company")):
        return
    if doc.doctype not in ALWAYS | SALES:
        return
    for row in doc.get("items") or []:
        new = tidy_text(row.get("description"), row.get("item_name"))
        if new:
            row.description = new
