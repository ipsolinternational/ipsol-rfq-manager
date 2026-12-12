"""Units on buying documents.

ERPNext's "Request for Quotation from Opportunity" leaves every row's stock UOM
as "Nos", so a fractional quantity in metres or square metres (2.17 SM) is
refused with "cannot be a fraction ... UOM Nos". Each row is set to the item's
own stock unit and conversion factor before validation."""

import frappe
from frappe.utils import flt


def _conversion(item_code, uom, stock_uom):
    if not uom or uom == stock_uom:
        return 1.0
    factor = frappe.db.get_value("UOM Conversion Detail", {"parent": item_code, "uom": uom}, "conversion_factor")
    if factor:
        return flt(factor)
    factor = frappe.db.get_value("UOM Conversion Factor", {"from_uom": uom, "to_uom": stock_uom},
                                 "value")
    return flt(factor) or None


def fix_units(doc, method=None):
    """before_validate on Request for Quotation, Supplier Quotation and Purchase Order."""
    if doc.docstatus != 0:
        return
    for row in doc.get("items") or []:
        if not row.get("item_code"):
            continue
        stock_uom = frappe.get_cached_value("Item", row.item_code, "stock_uom")
        if not stock_uom:
            continue
        uom = row.get("uom") or stock_uom
        factor = _conversion(row.item_code, uom, stock_uom)
        if factor is None:
            # unknown unit for this item (e.g. "SM" written for "Square Meter"):
            # the inquiry's quantity is in the item's own unit
            uom, factor = stock_uom, 1.0
        row.uom = uom
        row.stock_uom = stock_uom
        row.conversion_factor = factor
        if row.meta.has_field("stock_qty"):
            row.stock_qty = flt(row.qty) * factor
