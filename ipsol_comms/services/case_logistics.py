"""Opportunity tab "Logistics & Documents": every shipment of the case, freight
forwarder quotes (an RFQ to forwarders with the shipment's packing data), the
hired forwarder and the shipping-documents checklist."""

import frappe
from frappe.utils import cint, flt, nowdate, strip_html

from ipsol_comms.services import freight_calc
from ipsol_comms.services.common import safe_scope

FORWARDER_GROUP = "Freight Forwarding & Shipping Agents"
FREIGHT_ITEMS = {"Sea": "FREIGHT-SEA", "Air": "FREIGHT-AIR", "Road": "FREIGHT-ROAD", "Courier": "FREIGHT-COURIER"}
DEFAULT_DOCUMENTS = ("Commercial Invoice", "Packing List", "Bill of Lading / AWB", "Certificate of Origin",
                     "Mill Test Certificates", "Insurance Certificate", "Original Documents Courier")
TRANSPORT_DOCUMENT = {"Sea": "Bill of Lading (BL)", "Air": "Air Waybill (AWB)", "Road": "Truck Consignment Note (CMR)",
                      "Courier": "Courier Receipt / CN"}


def default_documents(mode):
    """Checklist for a shipment: the transport document named for its mode (BL for sea, AWB for air ...)."""
    return tuple(TRANSPORT_DOCUMENT.get(mode, d) if d == "Bill of Lading / AWB" else d for d in DEFAULT_DOCUMENTS)


def _shipments(cases, sales_orders, indents=None):
    names = set()
    if indents:
        names |= set(frappe.get_all("Shipment File", filters={"indent_order": ["in", indents], "docstatus": ["<", 2]},
                                    pluck="name"))
    if cases:
        names |= set(frappe.get_all("Shipment File", filters={"trade_file": ["in", cases], "docstatus": ["<", 2]},
                                    pluck="name"))
    if sales_orders:
        names |= set(frappe.get_all("Shipment File", filters={"sales_order": ["in", sales_orders],
                                    "docstatus": ["<", 2]}, pluck="name"))
    return sorted(names)


@frappe.whitelist()
def case_logistics(opportunity):
    doc = safe_scope("Opportunity", opportunity)
    from ipsol_comms.services.case_orders import build as orders_build
    orders = orders_build(doc, all_companies=True)
    cases = orders["cases"]
    so_rows = [s for s in orders["sales_orders"] if s.docstatus == 1]
    out = []
    for name in _shipments(cases, [s.name for s in so_rows], [i.name for i in orders.get("indent_orders") or []]):
        sf = frappe.get_doc("Shipment File", name)
        if not frappe.has_permission("Shipment File", "read", doc=sf):
            continue
        docs = [{"name": d.name, "document": d.document, "status": d.status or "Pending", "file": d.file,
                 "doc_date": str(d.doc_date) if d.doc_date else None, "remarks": d.remarks, "sent_via": d.get("sent_via")} for d in sf.get("documents") or []]
        freight = None
        if sf.get("freight_rfq"):
            freight = _freight_offers(sf.freight_rfq, sf.get("currency"))
        out.append({
            "name": sf.name, "status": sf.status, "mode": sf.mode, "shipment_part": sf.shipment_part,
            "company": sf.company, "customer": sf.customer, "sales_order": sf.sales_order,
            "incoterm": sf.incoterm, "named_place": sf.named_place, "pol": sf.port_of_loading,
            "pod": sf.port_of_discharge, "place_of_delivery": sf.place_of_delivery,
            "movement": sf.movement, "containers": sf.containers, "forwarder": sf.forwarder,
            "forwarder_supplier": sf.get("forwarder_supplier"), "freight_rfq": sf.get("freight_rfq"),
            "freight_supplier_quotation": sf.get("freight_supplier_quotation"),
            "freight_cost": flt(sf.get("freight_cost")), "freight_currency": sf.get("freight_currency"),
            "vessel": sf.vessel_flight, "booking_no": sf.booking_no, "bl": sf.bl_awb_no,
            "etd": str(sf.etd) if sf.etd else None, "eta": str(sf.eta) if sf.eta else None,
            "shipped_on": str(sf.shipped_on) if sf.shipped_on else None,
            "packages": cint(sf.total_packages), "gross": flt(sf.total_gross_weight), "net": flt(sf.total_net_weight),
            "cbm": flt(sf.total_cbm), "chargeable": flt(sf.chargeable_weight),
            "documents": docs, "docs_done": sum(1 for d in docs if d["status"] in ("Received", "Sent to Customer", "Not Required")),
            "freight": freight})
    from ipsol_comms.services.common import can_see_pricing
    show_value = can_see_pricing()
    sos = [{"name": s.name, "company": s.company, "customer_name": s.customer_name,
            "grand_total": s.grand_total if show_value else None,
            "currency": s.currency, "per_delivered": s.per_delivered} for s in so_rows]
    forwarders = frappe.get_all("Supplier", filters={"supplier_group": FORWARDER_GROUP, "disabled": 0},
                                fields=["name", "country", "custom_ipsol_rfq_email", "email_id"], limit_page_length=500)
    return {"cases": cases, "shipments": out, "sales_orders": sos, "estimates": estimate_rfqs(opportunity),
            "forwarders": [f for f in forwarders if f.custom_ipsol_rfq_email or f.email_id]}


def estimate_rfqs(opportunity):
    """Quotation-stage freight enquiries of the case: RFQs linked to the opportunity for a FREIGHT-* item."""
    rfqs = frappe.get_all("Request for Quotation", filters={"opportunity": opportunity, "docstatus": 1},
                          fields=["name", "transaction_date", "schedule_date", "custom_rfq_product_name"],
                          order_by="creation desc", limit_page_length=20)
    out = []
    for r in rfqs:
        if not frappe.db.exists("Request for Quotation Item", {"parent": r.name, "item_code": ["like", "FREIGHT-%"]}):
            continue
        f = _freight_offers(r.name)
        f.update({"date": str(r.transaction_date), "deadline": str(r.schedule_date) if r.schedule_date else None,
                  "title": r.custom_rfq_product_name})
        out.append(f)
    return out


def _freight_offers(rfq, currency=None):
    rows = frappe.get_all("Supplier Quotation Item", filters={"request_for_quotation": rfq, "docstatus": ["<", 2]},
                          fields=["parent", "item_code", "amount"], limit_page_length=0)
    by = {}
    for r in rows:
        by.setdefault(r.parent, 0)
        by[r.parent] += flt(r.amount)
    offers = []
    for sq, total in by.items():
        h = frappe.db.get_value("Supplier Quotation", sq, ["supplier", "currency", "grand_total", "docstatus",
                                                           "valid_till", "terms"], as_dict=True)
        offers.append({"name": sq, "supplier": h.supplier, "currency": h.currency, "total": flt(h.grand_total),
                       "docstatus": h.docstatus, "valid_till": str(h.valid_till) if h.valid_till else None,
                       "terms": strip_html(h.terms or "")[:300]})
    rq = frappe.get_doc("Request for Quotation", rfq)
    status = {}
    for s in rq.suppliers:
        status[s.get("custom_ipsol_response_status") or "Awaiting Reply"] = status.get(
            s.get("custom_ipsol_response_status") or "Awaiting Reply", 0) + 1
    return {"rfq": rfq, "invited": len(rq.suppliers), "status": status,
            "offers": sorted(offers, key=lambda o: o["total"] or 9e18)}


@frappe.whitelist(methods=["POST"])
def ensure_documents(shipment_file):
    """Add the standard document checklist to a shipment that has none yet."""
    sf = frappe.get_doc("Shipment File", shipment_file)
    sf.check_permission("write")
    if not sf.get("documents"):
        for d in default_documents(sf.mode):
            sf.append("documents", {"document": d, "status": "Pending"})
        sf.save()
    return len(sf.documents)


@frappe.whitelist(methods=["POST"])
def set_document(shipment_file, row, status=None, file=None, doc_date=None, remarks=None, sent_via=None):
    sf = frappe.get_doc("Shipment File", shipment_file)
    sf.check_permission("write")
    for d in sf.get("documents") or []:
        if d.name == row:
            if status:
                d.status = status
            if file is not None:
                d.file = file
            if doc_date is not None:
                d.doc_date = doc_date or None
            if remarks is not None:
                d.remarks = remarks
            if sent_via is not None:
                d.sent_via = sent_via
            if status in ("Received", "Sent to Customer") and not d.doc_date:
                d.doc_date = nowdate()
            sf.save()
            return d.status
    frappe.throw("Document row not found on this shipment.")


def _freight_item(mode):
    code = FREIGHT_ITEMS.get(mode or "Sea", "FREIGHT-SEA")
    if not frappe.db.exists("Item", code):
        group = next((g for g in ("Freight & Shipping Charges", "Services") if frappe.db.exists("Item Group", g)),
                     None) or frappe.db.get_value("Item Group", {"is_group": 0}, "name")
        frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": f"{mode or 'Sea'} freight and forwarding",
                        "item_group": group, "stock_uom": "Nos", "is_stock_item": 0,
                        "description": f"{mode or 'Sea'} freight and forwarding charges"}).insert(ignore_permissions=True)
    return code


def freight_text(sf):
    """The shipment data a forwarder needs - no customer or project names."""
    lines = [f"Mode: {sf.mode or 'Sea'}" + (f" ({sf.movement})" if sf.movement else ""),
             f"Incoterm of our purchase: {sf.incoterm or 'EXW'}" + (f" {sf.named_place}" if sf.named_place else ""),
             f"Pick-up / port of loading: {sf.dispatched_from or sf.port_of_loading or 'to be advised'}",
             f"Port of discharge: {sf.port_of_discharge or 'Karachi, Pakistan'}",
             f"Final place of delivery: {sf.place_of_delivery or sf.port_of_discharge or 'Karachi, Pakistan'}",
             f"Packages: {cint(sf.total_packages) or 'TBA'} | Gross weight: {flt(sf.total_gross_weight) or 'TBA'} kg"
             f" | Volume: {flt(sf.total_cbm) or 'TBA'} m3"
             + (f" | Chargeable: {flt(sf.chargeable_weight)} kg" if flt(sf.chargeable_weight) else ""),
             f"Containers: {sf.containers}" if sf.containers else "",
             f"Cargo: {strip_html(sf.goods_description or 'General industrial cargo, non-hazardous')[:300]}"]
    if sf.get("packages"):
        lines.append("Package list:")
        for p in sf.packages[:40]:
            lines.append(f"  {p.package_no}: {p.packing_type or ''} {flt(p.length_cm):g} x {flt(p.width_cm):g} x "
                         f"{flt(p.height_cm):g} cm, {flt(p.gross_weight):g} kg")
    return [l for l in lines if l]


@frappe.whitelist(methods=["POST"])
def make_freight_rfq(shipment_file, forwarders, deadline=None):
    """RFQ to freight forwarders for one shipment, from proc@ with the NIKEON template."""
    sf = frappe.get_doc("Shipment File", shipment_file)
    sf.check_permission("write")
    chosen = [f for f in (frappe.parse_json(forwarders) or []) if f]
    if not chosen:
        frappe.throw("Choose at least one freight forwarder.")
    rows = []
    for s in chosen:
        sup = frappe.get_doc("Supplier", s)
        email = (sup.get("custom_ipsol_rfq_email") or sup.email_id or "").split(",")[0].strip()
        if email:
            rows.append({"supplier": s, "contact": sup.supplier_primary_contact, "email_id": email, "send_email": 1})
    if not rows:
        frappe.throw("None of the chosen forwarders has an email address.")
    template = frappe.get_all("Request for Quotation", filters={"company": sf.company, "docstatus": 1,
                              "email_template": ["is", "set"]}, fields=["name"], order_by="creation desc", limit=1)
    src = frappe.get_doc("Request for Quotation", template[0].name) if template else None
    opp = None
    from ipsol_comms.services.shipping import _opportunity
    opp = _opportunity(sf)
    details = "".join(f"<p>{frappe.utils.escape_html(l)}</p>" for l in freight_text(sf))
    message = (f"<p>Dear Sir/Ma'am,</p><p><br></p><p>Please quote your best {sf.mode or 'sea'} freight and forwarding "
               f"charges for the shipment below.</p><p><br></p>{details}<p><br></p>"
               "<p>Kindly state the all-in rate with a breakdown (pick-up, origin charges, freight, destination "
               "charges), transit time, routing / carrier, free days at destination and validity.</p>")
    item = _freight_item(sf.mode)
    due = deadline or frappe.utils.add_days(nowdate(), 3)
    doc = frappe.get_doc({
        "doctype": "Request for Quotation", "company": sf.company, "transaction_date": nowdate(),
        "schedule_date": due, "opportunity": opp,
        "email_template": src.email_template if src else None, "subject": src.subject if src else None,
        "custom_ipsol_sender_account": src.get("custom_ipsol_sender_account") if src else None,
        "custom_rfq_product_name": f"{sf.mode or 'Sea'} Freight - {sf.name}",
        "message_for_supplier": message, "suppliers": rows,
        "items": [{"item_code": item, "qty": 1, "uom": "Nos", "stock_uom": "Nos", "conversion_factor": 1,
                   "schedule_date": due, "description": "<br>".join(frappe.utils.escape_html(l) for l in freight_text(sf))}]})
    doc.insert()
    doc.submit()
    sf.db_set("freight_rfq", doc.name)
    return {"rfq": doc.name, "invited": len(rows)}


@frappe.whitelist(methods=["POST"])
def hire_forwarder(shipment_file, supplier_quotation):
    sf = frappe.get_doc("Shipment File", shipment_file)
    sf.check_permission("write")
    sq = frappe.get_doc("Supplier Quotation", supplier_quotation)
    sf.forwarder_supplier = sq.supplier
    sf.forwarder = sf.forwarder or frappe.db.get_value("Supplier", sq.supplier, "supplier_name")
    sf.freight_supplier_quotation = sq.name
    sf.freight_cost = flt(sq.grand_total)
    sf.freight_currency = sq.currency
    sf.save()
    sf.add_comment("Comment", f"Freight forwarder hired: {sq.supplier} ({sq.name}, {sq.currency} {flt(sq.grand_total):,.2f})")
    return sf.forwarder_supplier


# ------------------------------------------------------------ quotation stage: freight estimate
def _forwarder_rows(forwarders):
    rows = []
    for s in [f for f in (frappe.parse_json(forwarders) or []) if f]:
        sup = frappe.get_doc("Supplier", s)
        email = (sup.get("custom_ipsol_rfq_email") or sup.email_id or "").split(",")[0].strip()
        if email:
            rows.append({"supplier": s, "contact": sup.supplier_primary_contact, "email_id": email, "send_email": 1})
    if not rows:
        frappe.throw("Choose at least one freight forwarder with an email address.")
    return rows


def _case_quotation(opportunity):
    q = frappe.get_all("Quotation", filters={"opportunity": opportunity, "docstatus": ["<", 2]},
                       fields=["name"], order_by="docstatus desc, creation desc", limit=1)
    return q[0].name if q else None


def _estimate(opportunity, quotation=None):
    src = quotation or _case_quotation(opportunity)
    doc = frappe.get_doc("Quotation", src) if src else frappe.get_doc("Opportunity", opportunity)
    lines = []
    for it in doc.get("items") or []:
        d = freight_calc.parse_description(it.get("description") or it.get("item_name") or "")
        d.setdefault("type", it.get("item_name") or "")
        lines.append(dict(d, item=it.idx, qty=flt(it.qty) or 1))
    if not lines:
        frappe.throw("No items on the quotation / opportunity to estimate the packing from.")
    return src or opportunity, freight_calc.estimate_packing(lines)


@frappe.whitelist()
def estimate_packing_list(opportunity, quotation=None):
    """Estimated weights, cases and CBM for the case's items (latest quotation, else the opportunity)."""
    safe_scope("Opportunity", opportunity)
    src, res = _estimate(opportunity, quotation)
    return {"source": src, "totals": res["totals"], "cases": res["cases"]}


@frappe.whitelist(methods=["POST"])
def make_estimate_freight_rfq(opportunity, forwarders, pickup, pol, pod="Karachi, Pakistan", inland=None,
                              deadline=None, quotation=None):
    """Freight enquiry at quotation stage: RFQ to forwarders from the company's RFQ mailbox and template,
    with the estimated packing list (xlsx) attached. Route and cargo only - no customer or project names."""
    opp = safe_scope("Opportunity", opportunity)
    frappe.has_permission("Request for Quotation", "create", throw=True)
    rows = _forwarder_rows(forwarders)
    src_name, res = _estimate(opportunity, quotation)
    company = opp.get("company") or frappe.defaults.get_user_default("Company")
    tmpl = frappe.get_all("Request for Quotation", filters={"company": company, "docstatus": 1,
                          "email_template": ["is", "set"]}, fields=["name"], order_by="creation desc", limit=1)
    src = frappe.get_doc("Request for Quotation", tmpl[0].name) if tmpl else None
    t = res["totals"]
    due = deadline or frappe.utils.add_days(nowdate(), 3)
    item = _freight_item("Sea")
    port = pod.split(",")[0]
    doc = frappe.get_doc({
        "doctype": "Request for Quotation", "company": company, "transaction_date": nowdate(),
        "schedule_date": due, "opportunity": opportunity,
        "email_template": src.email_template if src else None,
        "custom_ipsol_sender_account": src.get("custom_ipsol_sender_account") if src else None,
        "letter_head": (src.get("letter_head") if src else None)
        or frappe.db.get_value("Company", company, "default_letter_head"),
        "custom_rfq_product_name": f"Sea Freight to {port} (LCL, approx. {t['gross_kg']:g} kg / {t['cbm']:g} CBM)",
        "message_for_supplier": freight_calc.enquiry_html(t, pickup, pol, pod, inland=inland),
        "suppliers": rows,
        "items": [{"item_code": item, "qty": 1, "uom": "Nos", "stock_uom": "Nos", "conversion_factor": 1,
                   "schedule_date": due,
                   "description": f"<p><b>Type:</b> Sea freight, LCL<br><b>Quantity:</b> 1 shipment</p><ul>"
                                  f"<li><b>Route:</b> EXW {frappe.utils.escape_html(pickup)} → CFR "
                                  f"{frappe.utils.escape_html(pod)}</li><li><b>Cargo:</b> {t['cases']} plywood cases, "
                                  f"approx. {t['gross_kg']:g} kg, {t['cbm']:g} CBM</li></ul>"}]})
    doc.insert()
    from frappe.utils.xlsxutils import make_xlsx
    content = make_xlsx(freight_calc.packing_rows(res), "Estimated Packing List").getvalue()
    fname = f"Estimated Packing List {doc.name}.xlsx"
    for dt, dn, private in (("Request for Quotation", doc.name, 0), ("Opportunity", opportunity, 1)):
        frappe.get_doc({"doctype": "File", "file_name": fname, "attached_to_doctype": dt, "attached_to_name": dn,
                        "is_private": private, "content": content}).insert()
    doc.submit()
    opp.add_comment("Comment", f"Freight estimate requested: {doc.name} to {len(rows)} forwarders "
                               f"({t['cases']} cases, {t['gross_kg']:g} kg, {t['cbm']:g} CBM, from {src_name}).")
    return {"rfq": doc.name, "invited": len(rows), "totals": t}
