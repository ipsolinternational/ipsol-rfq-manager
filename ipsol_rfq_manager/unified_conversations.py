"""Permission-aware shared conversations for customer and procurement documents.

Email content remains in Communication. Include/exclude is scoped to a deal (and
supplier), so removing an email here never deletes or reassigns the source email.
"""
from collections import defaultdict
from hashlib import sha256

import frappe
from frappe.utils import cint, getdate, today, sanitize_html

from ipsol_rfq_manager.conversation_policy import (
    CUSTOMER_TYPES, SUPPLIER_TYPES, DOCUMENT_TYPES, addresses, company_domain,
    is_internal, opposite_addresses, reference_matches, reply_recipients, scope_key,
)

MAX_DOCUMENTS = 1000
MAX_MESSAGES = 5000
HEADER_FIELDS = ["name", "subject", "sender", "recipients", "cc", "communication_date", "creation", "sent_or_received", "has_attachment", "reference_doctype", "reference_name", "email_account", "custom_customer_read", "custom_rfq_read", "custom_rfq_supplier", "custom_deal_opportunity", "ipsol_company"]
# Explicit transaction relationships; customer/supplier histories never cross sides.
CHILD_LINKS = {
    "Sales Order": {"prevdoc_docname": "Quotation"},
    "Delivery Note": {"against_sales_order": "Sales Order", "sales_order": "Sales Order"},
    "Sales Invoice": {"sales_order": "Sales Order", "delivery_note": "Delivery Note"},
    "Supplier Quotation": {"request_for_quotation": "Request for Quotation"},
    "Purchase Order": {"supplier_quotation": "Supplier Quotation"},
    "Purchase Receipt": {"purchase_order": "Purchase Order"},
    "Purchase Invoice": {"purchase_order": "Purchase Order", "purchase_receipt": "Purchase Receipt"},
}
HEADER_LINKS = {"Quotation": {"opportunity": "Opportunity"}, "Opportunity": {"party_name": "Lead"}}


def _rows(dt, filters, fields=None, **kwargs):
    return frappe.get_list(dt, filters=filters, fields=fields or ["name"], limit_page_length=MAX_DOCUMENTS + 1, **kwargs)


def _check_size(rows, label, limit=MAX_DOCUMENTS):
    if len(rows) > limit:
        frappe.throw("Too many {0}. Open a more specific document or narrow your search.".format(label))
    return rows


def _parents(doc):
    for field, target in HEADER_LINKS.get(doc.doctype, {}).items():
        if doc.get(field) and (field != "party_name" or doc.get("opportunity_from") == "Lead"):
            yield target, doc.get(field)
    for item in doc.get("items") or []:
        for field, target in CHILD_LINKS.get(doc.doctype, {}).items():
            if item.get(field):
                yield target, item.get(field)


def _party(doc):
    if doc.doctype in SUPPLIER_TYPES:
        return "Supplier", doc.get("supplier")
    if doc.doctype == "Lead":
        return "Lead", doc.name
    if doc.doctype == "Opportunity":
        return doc.get("opportunity_from"), doc.get("party_name")
    if doc.doctype == "Quotation":
        return doc.get("quotation_to"), doc.get("party_name")
    return "Customer", doc.get("customer")


def _compatible_party(left, right):
    if not left[1] or not right[1] or left == right:
        return True
    if {left[0], right[0]} == {"Lead", "Customer"}:
        lead = left[1] if left[0] == "Lead" else right[1]
        customer = left[1] if left[0] == "Customer" else right[1]
        return frappe.db.get_value("Customer", customer, "lead_name") == lead
    return False


def _allowed_document(doc, company, party, supplier, side):
    if doc.doctype not in side or not frappe.has_permission(doc.doctype, "read", doc=doc):
        return False
    other_company = doc.get("company") or doc.get("ipsol_conversation_company")
    if company and other_company and other_company != company:
        return False
    if supplier and doc.get("supplier") and doc.supplier != supplier:
        return False
    return side == SUPPLIER_TYPES or _compatible_party(party, _party(doc))


def _discover(initial, supplier=None):
    side = CUSTOMER_TYPES if initial.doctype in CUSTOMER_TYPES else SUPPLIER_TYPES
    company = initial.get("company") or initial.get("ipsol_conversation_company")
    party = _party(initial)
    docs = {(initial.doctype, initial.name): initial}
    if not company:
        return docs
    frontier = list(docs)
    while frontier:
        batch = frontier
        frontier = []
        candidates = set()
        for key in batch:
            candidates.update(_parents(docs[key]))
        grouped = defaultdict(list)
        for dt, name in batch:
            grouped[dt].append(name)
        for child_dt, mapping in HEADER_LINKS.items():
            if child_dt not in side:
                continue
            for field, target in mapping.items():
                if target not in grouped or not frappe.get_meta(child_dt).has_field(field):
                    continue
                filters = {field: ["in", grouped[target]], "docstatus": ["<", 2]}
                if field == "party_name":
                    filters["opportunity_from"] = "Lead"
                    # A lead can have many independent enquiries. Its tab lists its
                    # own email; each Opportunity owns its separate deal history.
                    continue
                for row in _check_size(_rows(child_dt, filters), "linked documents"):
                    candidates.add((child_dt, row.name))
        for child_dt, mapping in CHILD_LINKS.items():
            if child_dt not in side:
                continue
            child_meta = frappe.get_meta(child_dt + " Item")
            for field, target in mapping.items():
                if target not in grouped or not child_meta.has_field(field):
                    continue
                rows = frappe.get_all(child_dt + " Item", filters={field: ["in", grouped[target]], "parenttype": child_dt, "docstatus": ["<", 2]}, pluck="parent", group_by="parent", limit_page_length=MAX_DOCUMENTS + 1)
                for parent in _check_size(rows, "linked documents"):
                    candidates.add((child_dt, parent))
        candidate_groups = defaultdict(list)
        for dt, name in candidates - set(docs):
            candidate_groups[dt].append(name)
        for dt, names in candidate_groups.items():
            filters = {"name": ["in", names]}
            meta = frappe.get_meta(dt)
            if company and meta.has_field("company"):
                filters["company"] = company
            if supplier and meta.has_field("supplier"):
                filters["supplier"] = supplier
            # Filter permitted company/supplier parents in one database query
            # before loading documents, especially for an RFQ with 500 vendors.
            for visible in _check_size(_rows(dt, filters), "linked documents"):
                doc = frappe.get_doc(dt, visible.name)
                if _allowed_document(doc, company, party, supplier, side):
                    if dt == "Opportunity" and any(k[0] == "Opportunity" for k in docs) and initial.doctype != "Lead":
                        continue
                    docs[(dt, doc.name)] = doc
                    frontier.append((dt, doc.name))
        _check_size(docs, "linked documents")
    return docs


def _party_addresses(doc, docs, supplier):
    values = []
    for related in docs.values():
        values.extend([related.get("contact_email"), related.get("email_id")])
        if related.doctype == "Request for Quotation":
            values.extend(row.email_id for row in related.get("suppliers") or [] if row.supplier == supplier)
    ptype, pname = ("Supplier", supplier) if supplier else _party(doc)
    if ptype in ("Customer", "Supplier", "Lead") and pname and frappe.has_permission(ptype, "read", doc=pname):
        party = frappe.get_doc(ptype, pname)
        values.append(party.get("email_id"))
        contact = party.get("supplier_primary_contact") or party.get("customer_primary_contact")
        if contact and frappe.has_permission("Contact", "read", doc=contact):
            values.extend(row.email_id for row in frappe.get_doc("Contact", contact).get("email_ids") or [])
    return addresses(*values)


def context(doctype, name, supplier=None):
    if doctype not in DOCUMENT_TYPES:
        frappe.throw("Unsupported conversation document.")
    doc = frappe.get_doc(doctype, name)
    doc.check_permission("read")
    side = "customer" if doctype in CUSTOMER_TYPES else "supplier"
    if side == "supplier":
        supplier = supplier or doc.get("supplier")
        if doctype == "Request for Quotation":
            if not supplier or supplier not in {row.supplier for row in doc.get("suppliers") or []}:
                frappe.throw("Select a supplier on this RFQ.")
        if not supplier or (doc.get("supplier") and supplier != doc.supplier):
            frappe.throw("Supplier does not match this document.")
        frappe.get_doc("Supplier", supplier).check_permission("read")
    elif supplier:
        frappe.throw("Customer conversations cannot contain supplier emails.")
    docs = _discover(doc, supplier)
    anchors = [key for key in docs if key[0] == ("Opportunity" if side == "customer" else "Request for Quotation")]
    root = anchors[0] if len(anchors) == 1 else (doctype, name)
    company = doc.get("company") or doc.get("ipsol_conversation_company") or next((d.get("company") for d in docs.values() if d.get("company")), None)
    return {"doc": doc, "docs": docs, "side": side, "supplier": supplier, "company": company, "root": root, "scope": scope_key(*root, supplier), "addresses": _party_addresses(doc, docs, supplier)}


def _links(ctx):
    if not frappe.db.exists("DocType", "IPSOL Conversation Link"):
        return {}
    # The table is private. Every caller first checks the parent document and
    # each Communication; generic Desk access cannot expose these mappings.
    return {r.communication: r for r in frappe.get_all("IPSOL Conversation Link", filters={"scope_key": ctx["scope"]}, fields=["name", "communication", "state", "reason"], limit_page_length=0)}


def _company_matches(ctx, comm):
    if not ctx["company"]:
        return False
    if comm.get("ipsol_company"):
        return not ctx["company"] or comm.ipsol_company == ctx["company"]
    dt, name = comm.get("reference_doctype"), comm.get("reference_name")
    if dt in DOCUMENT_TYPES and name and frappe.db.exists(dt, name):
        other = frappe.get_doc(dt, name)
        if other.get("company"):
            return other.company == ctx["company"]
    account = comm.get("email_account")
    if account and frappe.get_meta("Email Account").has_field("ipsol_company"):
        company = frappe.db.get_value("Email Account", account, "ipsol_company")
        if company:
            return company == ctx["company"]
    domain = company_domain(ctx["company"])
    own = addresses(comm.get("recipients"), comm.get("cc")) if comm.get("sent_or_received") == "Received" else addresses(comm.get("sender"))
    return bool(domain and any(address.rsplit("@", 1)[1] == domain for address in own))


def _belongs(ctx, comm, links=None):
    if comm.get("communication_medium") not in (None, "Email"):
        return False
    links = links if links is not None else _links(ctx)
    override = links.get(comm.name)
    if override and override.state == "Excluded":
        return False
    ref = (comm.get("reference_doctype"), comm.get("reference_name"))
    forbidden = SUPPLIER_TYPES + ("Supplier",) if ctx["side"] == "customer" else CUSTOMER_TYPES + ("Customer",)
    if ref[0] in forbidden:
        return False
    if comm.get("ipsol_company") and ctx["company"] and comm.ipsol_company != ctx["company"]:
        return False
    if ref not in ctx["docs"] and not _company_matches(ctx, comm):
        return False
    if override and override.state == "Included":
        return _company_matches(ctx, comm)
    linked = ref in ctx["docs"]
    if ctx["side"] == "customer":
        linked = linked or (comm.get("custom_deal_opportunity") and ("Opportunity", comm.custom_deal_opportunity) in ctx["docs"])
        # A Lead's inbox can contain many independent RFQs; do not include all
        # of it in every derived Opportunity merely because the party matches.
        if ref[0] == "Lead" and ctx["root"][0] == "Opportunity":
            linked = comm.get("custom_deal_opportunity") == ctx["root"][1]
        return bool(linked)
    if not linked:
        return False
    explicit = comm.get("custom_rfq_supplier")
    if explicit:
        return explicit == ctx["supplier"]
    if ref[0] != "Request for Quotation":
        source = ctx["docs"].get(ref)
        return bool(source and source.get("supplier") == ctx["supplier"])
    rfq = ctx["docs"][ref]
    if any(row.get("ipsol_communication") == comm.name and row.supplier == ctx["supplier"] for row in rfq.suppliers):
        return True
    matched = {row.supplier for row in rfq.suppliers if addresses(row.email_id) & opposite_addresses(comm)}
    return matched == {ctx["supplier"]}


def _all_headers(ctx, include_excluded=False):
    grouped = defaultdict(list)
    for dt, name in ctx["docs"]:
        grouped[dt].append(name)
    filters = [{"reference_doctype": dt, "reference_name": ["in", names]} for dt, names in grouped.items()]
    if grouped.get("Opportunity") and ctx["side"] == "customer":
        filters.append({"custom_deal_opportunity": ["in", grouped["Opportunity"]]})
    links = _links(ctx)
    if links:
        filters.append({"name": ["in", list(links)]})
    unique = {}
    fields = [f for f in HEADER_FIELDS if f in ("name", "creation") or frappe.get_meta("Communication").has_field(f)]
    for query in filters:
        query["communication_medium"] = "Email"
        rows = frappe.get_list("Communication", filters=query, fields=fields, order_by="creation desc, name desc", limit_page_length=MAX_MESSAGES + 1)
        _check_size(rows, "emails", MAX_MESSAGES)
        for row in rows:
            if _belongs(ctx, row, links):
                row["excluded"] = False
                unique[row.name] = row
            elif include_excluded and row.name in links and links[row.name].state == "Excluded":
                row["excluded"] = True
                row["exclusion_reason"] = links[row.name].reason
                unique[row.name] = row
    _check_size(unique, "emails", MAX_MESSAGES)
    return sorted(unique.values(), key=lambda row: (str(row.communication_date or row.creation), row.name), reverse=True)


def _counts(rows, side):
    read_field = "custom_customer_read" if side == "customer" else "custom_rfq_read"
    incoming = [r for r in rows if not r.get("excluded") and r.sent_or_received == "Received" and not is_internal(r.sender)]
    return {"unread": sum(not cint(r.get(read_field)) for r in incoming), "today": sum(getdate(r.communication_date or r.creation) == getdate(today()) for r in incoming), "last_received": max((str(r.communication_date or r.creation) for r in incoming), default=None)}


@frappe.whitelist()
def headers(doctype, name, supplier=None, start=0, page_length=40, include_excluded=0):
    ctx = context(doctype, name, supplier)
    rows = _all_headers(ctx, bool(cint(include_excluded)))
    start, size = max(0, cint(start)), min(100, max(1, cint(page_length)))
    return {"rows": rows[start:start + size], "has_more": len(rows) > start + size, "total": len(rows), "counts": _counts(rows, ctx["side"]), "side": ctx["side"], "company": ctx["company"], "supplier": ctx["supplier"], "can_write": frappe.has_permission(doctype, "write", doc=ctx["doc"]), "linked_documents": [{"doctype": dt, "name": n} for dt, n in sorted(ctx["docs"])]}


def _get_message(ctx, communication, allow_excluded=False):
    doc = frappe.get_doc("Communication", communication)
    doc.check_permission("read")
    links = _links(ctx)
    excluded = links.get(communication) and links[communication].state == "Excluded"
    if doc.communication_medium != "Email" or not (_belongs(ctx, doc, links) or (allow_excluded and excluded)):
        frappe.throw("Email is not part of this conversation.")
    return doc


@frappe.whitelist()
def message(doctype, name, communication, supplier=None):
    ctx = context(doctype, name, supplier)
    doc = _get_message(ctx, communication)
    files = frappe.get_list("File", filters={"attached_to_doctype": "Communication", "attached_to_name": communication}, fields=["name", "file_name", "file_url", "is_private"], limit_page_length=0)
    return {**{f: doc.get(f) for f in HEADER_FIELDS}, "content": sanitize_html(doc.content or ""), "files": files}


@frappe.whitelist(methods=["POST"])
def set_read(doctype, name, communication, supplier=None, read=1):
    ctx = context(doctype, name, supplier)
    ctx["doc"].check_permission("write")
    doc = _get_message(ctx, communication)
    if doc.sent_or_received != "Received":
        frappe.throw("Only incoming emails have an unread status.")
    field = "custom_customer_read" if ctx["side"] == "customer" else "custom_rfq_read"
    # Team read-state is metadata only; no message content/reference is mutated.
    frappe.db.set_value("Communication", communication, field, 1 if cint(read) else 0, update_modified=False)
    from ipsol_rfq_manager.customer_counters import queue_context
    queue_context(doctype, name, ctx["supplier"])
    return {"read": bool(cint(read))}


@frappe.whitelist(methods=["POST"])
def set_link(doctype, name, communication, action, supplier=None, reason=None):
    ctx = context(doctype, name, supplier)
    ctx["doc"].check_permission("write")
    if action not in ("include", "exclude", "restore"):
        frappe.throw("Select Include, Exclude or Restore.")
    comm = frappe.get_doc("Communication", communication)
    comm.check_permission("read")
    if comm.communication_medium != "Email":
        frappe.throw("Only email communications can be linked.")
    frappe.db.get_value(ctx["doc"].doctype, ctx["doc"].name, "name", for_update=True)
    existing = _links(ctx).get(communication)
    if action == "exclude":
        _get_message(ctx, communication)
    else:
        comm.check_permission("write")
        if not (opposite_addresses(comm) & ctx["addresses"]) and not (reason or "").strip():
            frappe.throw("This address is not a known party contact. Enter a reason confirming why the email belongs to this conversation.")
        if not _company_matches(ctx, comm):
            frappe.throw("The email company cannot be verified. Set the mailbox's IPSOL Conversation Company first.")
        forbidden = SUPPLIER_TYPES + ("Supplier",) if ctx["side"] == "customer" else CUSTOMER_TYPES + ("Customer",)
        if comm.reference_doctype in forbidden:
            frappe.throw("Customer and supplier communications must remain separate.")
        if comm.reference_doctype in DOCUMENT_TYPES and comm.reference_name and (comm.reference_doctype, comm.reference_name) not in ctx["docs"]:
            other = frappe.get_doc(comm.reference_doctype, comm.reference_name)
            other.check_permission("read")
            if not _compatible_party(("Supplier", ctx["supplier"]) if ctx["supplier"] else _party(ctx["doc"]), _party(other)) or (other.get("company") and other.company != ctx["company"]):
                frappe.throw("This email belongs to another party or company.")
        if ctx["supplier"] and comm.get("custom_rfq_supplier") and comm.custom_rfq_supplier != ctx["supplier"]:
            frappe.throw("This communication is explicitly assigned to a different supplier.")
        if ctx["supplier"] and comm.reference_doctype == "Request for Quotation" and (comm.reference_doctype, comm.reference_name) in ctx["docs"]:
            rfq_doc = ctx["docs"][(comm.reference_doctype, comm.reference_name)]
            known = {row.supplier for row in rfq_doc.suppliers if addresses(row.email_id) & opposite_addresses(comm)}
            if len(known) == 1 and ctx["supplier"] not in known and comm.get("custom_rfq_supplier") != ctx["supplier"]:
                frappe.throw("This email matches another RFQ supplier. Use Correct Supplier Link to reassign it explicitly.")
    state = "Excluded" if action == "exclude" else "Included"
    if existing:
        record = frappe.get_doc("IPSOL Conversation Link", existing.name)
        record.state = state
        record.reason = reason or ""
        record.save(ignore_permissions=True)
    else:
        record = frappe.get_doc({"doctype": "IPSOL Conversation Link", "link_key": sha256((ctx["scope"] + "\x1f" + communication).encode()).hexdigest(), "scope_key": ctx["scope"], "reference_doctype": ctx["root"][0], "reference_name": ctx["root"][1], "supplier": ctx["supplier"], "company": ctx["company"], "communication": communication, "state": state, "reason": reason or ""})
        record.insert(ignore_permissions=True)
    ctx["doc"].add_comment("Comment", text="Conversation {0}: {1}".format(state.lower(), frappe.utils.escape_html(communication)))
    from ipsol_rfq_manager.customer_counters import queue_context
    queue_context(doctype, name, ctx["supplier"])
    return {"state": state}


@frappe.whitelist()
def candidates(doctype, name, supplier=None, reference=None):
    ctx = context(doctype, name, supplier)
    ctx["doc"].check_permission("write")
    reference = (reference or ctx["doc"].get("custom_customer_rfq_number") or ctx["root"][1]).strip()
    if len(reference) < 3:
        frappe.throw("Enter at least three characters of the exact RFQ reference.")
    fields = list(HEADER_FIELDS) + ["content"]
    fields = [f for f in fields if f in ("name", "creation") or frappe.get_meta("Communication").has_field(f)]
    rows = frappe.get_list("Communication", filters={"communication_medium": "Email"}, or_filters={"subject": ["like", "%" + reference + "%"], "content": ["like", "%" + reference + "%"]}, fields=fields, order_by="creation desc", limit_page_length=501)
    _check_size(rows, "reference matches", 500)
    result = []
    forbidden = SUPPLIER_TYPES + ("Supplier",) if ctx["side"] == "customer" else CUSTOMER_TYPES + ("Customer",)
    for row in rows:
        if row.reference_doctype in forbidden or _belongs(ctx, row):
            continue
        if reference_matches(reference, (row.subject or "") + " " + (row.content or "")) and _company_matches(ctx, row) and opposite_addresses(row) & ctx["addresses"]:
            row.pop("content", None)
            result.append(row)
    return {"rows": result, "reference": reference, "explanation": "Exact reference, company mailbox and known party email must all match. Review candidates before linking."}


def _supplier_tiles(rfq, include_message_ids=False):
    """Batch every supplier's linked transaction headers; never load mail bodies."""
    doc = frappe.get_doc("Request for Quotation", rfq)
    doc.check_permission("read")
    visible = {r.name for r in frappe.get_list("Supplier", filters={"name": ["in", [r.supplier for r in doc.suppliers]]}, fields=["name"], limit_page_length=0)}
    suppliers = {row.supplier: row for row in doc.suppliers if row.supplier in visible}
    if not suppliers:
        return []
    fields = [f for f in HEADER_FIELDS if f in ("name", "creation") or frappe.get_meta("Communication").has_field(f)]
    source_suppliers = {}
    sources = {"Request for Quotation": [rfq]}
    quotes = []
    # Discover descendants in fixed batches. Parent lists always pass through
    # get_list company/supplier permission filters before any email is loaded.
    for child_dt in ("Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice"):
        parents = set()
        for field, target in CHILD_LINKS[child_dt].items():
            if not sources.get(target) or not frappe.get_meta(child_dt + " Item").has_field(field):
                continue
            parents.update(frappe.get_all(child_dt + " Item", filters={field: ["in", sources[target]], "parenttype": child_dt, "docstatus": ["<", 2]}, pluck="parent", group_by="parent", limit_page_length=MAX_DOCUMENTS + 1))
        _check_size(parents, "linked supplier documents")
        headers_list = frappe.get_list(child_dt, filters={"name": ["in", list(parents)], "company": doc.company, "supplier": ["in", list(suppliers)], "docstatus": ["<", 2]}, fields=["name", "supplier", "docstatus"], limit_page_length=MAX_DOCUMENTS + 1) if parents else []
        _check_size(headers_list, "linked supplier documents")
        sources[child_dt] = [row.name for row in headers_list]
        for row in headers_list:
            source_suppliers[(child_dt, row.name)] = row.supplier
        if child_dt == "Supplier Quotation":
            quotes = headers_list
    messages = []
    for dt, names in sources.items():
        if names:
            messages.extend(frappe.get_list("Communication", filters={"reference_doctype": dt, "reference_name": ["in", names], "communication_medium": "Email"}, fields=fields, limit_page_length=MAX_MESSAGES + 1))
    _check_size(messages, "emails", MAX_MESSAGES)
    scope_to_supplier = {scope_key("Request for Quotation", rfq, supplier): supplier for supplier in suppliers}
    links = frappe.get_all("IPSOL Conversation Link", filters={"scope_key": ["in", list(scope_to_supplier)]}, fields=["scope_key", "communication", "state"], limit_page_length=0)
    manual_names = {link.communication for link in links if link.state == "Included"}
    if manual_names:
        messages += frappe.get_list("Communication", filters={"name": ["in", list(manual_names)], "communication_medium": "Email"}, fields=fields, limit_page_length=MAX_MESSAGES + 1)
    included, excluded = defaultdict(set), defaultdict(set)
    for link in links:
        (included if link.state == "Included" else excluded)[scope_to_supplier[link.scope_key]].add(link.communication)
    by_supplier = defaultdict(dict)
    email_map = defaultdict(set)
    queued = {}
    for supplier, row in suppliers.items():
        for email in addresses(row.email_id):
            email_map[email].add(supplier)
        if row.get("ipsol_communication"):
            queued[row.ipsol_communication] = supplier
    for message in messages:
        if message.get("ipsol_company") and message.ipsol_company != doc.company:
            continue
        if message.reference_doctype in CUSTOMER_TYPES + ("Customer",):
            continue
        targets = set()
        native_supplier = source_suppliers.get((message.reference_doctype, message.reference_name))
        if native_supplier:
            if not message.get("custom_rfq_supplier") or message.custom_rfq_supplier == native_supplier:
                targets.add(native_supplier)
        elif (message.reference_doctype, message.reference_name) == ("Request for Quotation", rfq):
            if message.get("custom_rfq_supplier") in suppliers:
                targets.add(message.custom_rfq_supplier)
            elif message.name in queued:
                targets.add(queued[message.name])
            else:
                for email in opposite_addresses(message):
                    targets.update(email_map[email])
                # Shared addresses are ambiguous. Staff must link explicitly.
                if len(targets) != 1:
                    targets.clear()
        targets.update(supplier for supplier in suppliers if message.name in included[supplier])
        for supplier in targets:
            if message.name not in excluded[supplier]:
                by_supplier[supplier][message.name] = message
    result = []
    for supplier, row in suppliers.items():
        item = {"supplier": supplier, "status": row.get("ipsol_response_status") or "Awaiting Reply", "email": row.email_id, "counts": _counts(list(by_supplier[supplier].values()), "supplier"), "quotations": [quote for quote in quotes if quote.supplier == supplier]}
        if include_message_ids:
            item["unread_names"] = [message.name for message in by_supplier[supplier].values() if message.sent_or_received == "Received" and not is_internal(message.sender) and not cint(message.get("custom_rfq_read"))]
        result.append(item)
    return result


@frappe.whitelist()
def supplier_tiles(rfq):
    return _supplier_tiles(rfq)


@frappe.whitelist()
def compose_context(doctype, name, supplier=None, communication=None, mode="new"):
    ctx = context(doctype, name, supplier)
    ctx["doc"].check_permission("email")
    if mode not in ("new", "reply", "all", "forward", "conversation"):
        frappe.throw("Unsupported email action.")
    domain = company_domain(ctx["company"])
    accounts = frappe.get_all("Email Account", filters={"enable_outgoing": 1}, fields=["name", "email_id", "ipsol_company"], limit_page_length=0)
    company_senders = [row.email_id for row in accounts if (row.ipsol_company == ctx["company"] if row.ipsol_company else domain and row.email_id.lower().rsplit("@", 1)[-1] == domain)]
    if not company_senders:
        frappe.throw("Configure an outgoing Email Account for this document's company.")
    output = {"senders": company_senders, "recipients": ", ".join(sorted(ctx["addresses"])), "cc": "", "subject": "{0}: {1}{2}".format(doctype, name, " — " + ctx["supplier"] if ctx["supplier"] else ""), "message": "", "attachments": []}
    if mode == "new":
        return output
    if mode == "conversation":
        headers_list = _all_headers(ctx)
        if len(headers_list) > 200:
            frappe.throw("This conversation has more than 200 emails. Forward individual threads instead.")
        documents = [_get_message(ctx, row.name) for row in reversed(headers_list)]
    else:
        if not communication:
            frappe.throw("Select an email first.")
        documents = [_get_message(ctx, communication)]
    if not documents:
        frappe.throw("No emails to forward.")
    latest = documents[-1]
    if mode in ("reply", "all"):
        output["recipients"], output["cc"] = reply_recipients(latest, company_senders, mode == "all")
        output["subject"] = latest.subject if (latest.subject or "").lower().startswith("re:") else "Re: " + (latest.subject or "")
        output["last_email"] = {"name": latest.name, "content": sanitize_html(latest.content or ""), "sender": latest.sender, "recipients": latest.recipients, "cc": latest.cc, "communication_date": str(latest.communication_date or latest.creation)}
    else:
        output["recipients"] = ""
        output["subject"] = "Fwd: " + (latest.subject or name)
        body, attachments = [], {}
        for doc in documents:
            body.append("<hr><p><b>{0}</b><br>{1}<br>{2}</p>{3}".format(frappe.utils.escape_html(doc.subject or ""), frappe.utils.escape_html(doc.sender or ""), frappe.utils.escape_html(str(doc.communication_date or doc.creation)), sanitize_html(doc.content or "")))
            for file in frappe.get_list("File", filters={"attached_to_doctype": "Communication", "attached_to_name": doc.name}, fields=["name", "file_name", "file_url", "is_private"], limit_page_length=0):
                attachments[file.name] = file
        output["message"] = "".join(body)
        output["attachments"] = list(attachments.values())
    return output


def stamp_company(doc, method=None):
    """Communication validate hook. Never infer a party from a partial subject."""
    if doc.get("communication_medium") != "Email" or not doc.meta.has_field("ipsol_company"):
        return
    if doc.reference_doctype in DOCUMENT_TYPES and doc.reference_name and frappe.db.exists(doc.reference_doctype, doc.reference_name):
        source = frappe.get_doc(doc.reference_doctype, doc.reference_name)
        if source.get("company"):
            doc.ipsol_company = source.company
        if source.doctype == "Request for Quotation" and not doc.get("custom_rfq_supplier"):
            suppliers = {row.supplier for row in source.suppliers if addresses(row.email_id) & opposite_addresses(doc)}
            if len(suppliers) == 1:
                doc.custom_rfq_supplier = next(iter(suppliers))


@frappe.whitelist(methods=["POST"])
def reassign_supplier(rfq, communication, supplier):
    """Correct an explicit RFQ supplier assignment without moving the email."""
    ctx = context("Request for Quotation", rfq, supplier)
    ctx["doc"].check_permission("write")
    comm = frappe.get_doc("Communication", communication)
    comm.check_permission("read")
    comm.check_permission("write")
    if comm.communication_medium != "Email" or (comm.reference_doctype, comm.reference_name) != ("Request for Quotation", rfq):
        frappe.throw("Reassignment is limited to emails directly linked to this RFQ.")
    if not _company_matches(ctx, comm):
        frappe.throw("Email and RFQ must belong to the same company.")
    frappe.db.get_value("Communication", communication, "name", for_update=True)
    previous = comm.get("custom_rfq_supplier")
    if previous and previous != supplier and previous in {row.supplier for row in ctx["doc"].suppliers}:
        set_link("Request for Quotation", rfq, communication, "exclude", previous, "Supplier assignment corrected")
    comm.custom_rfq_supplier = supplier
    comm.save()
    set_link("Request for Quotation", rfq, communication, "include", supplier, "Supplier assignment corrected")
    return {"supplier": supplier, "previous_supplier": previous}


def auto_link_reference(communication):
    """Link only one unambiguous exact reference + company + party email match.

    Runs in a background worker. Unknown contacts and ambiguous matches stay in
    the review queue. It never overwrites an existing transaction reference.
    """
    if not cint(frappe.conf.get("ipsol_customer_conversation_app")):
        return
    previous_user = frappe.session.user
    try:
        frappe.set_user("Administrator")
        if not frappe.db.exists("Communication", communication):
            return
        doc = frappe.get_doc("Communication", communication)
        if doc.communication_medium != "Email" or doc.sent_or_received != "Received" or doc.get("custom_deal_opportunity") or doc.reference_doctype in set(DOCUMENT_TYPES) - {"Lead"}:
            return
        text = (doc.subject or "") + " " + (doc.content or "")
        matches = []
        fields = [field for field in ("custom_customer_rfq_number", "custom_customer_rfq_no", "customer_rfq_number", "custom_rfq_no") if frappe.get_meta("Opportunity").has_field(field)]
        if fields and doc.reference_doctype != "Supplier":
            opportunities = frappe.get_all("Opportunity", fields=["name", "company"] + fields, filters={"status": ["not in", ["Lost", "Closed", "Converted"]]}, limit_page_length=2001)
            # Refuse a partial search: otherwise the apparent single match may
            # have an unexamined duplicate beyond the page limit.
            if len(opportunities) > 2000:
                return
            for opportunity in opportunities:
                if not any(reference_matches(opportunity.get(field), text) for field in fields):
                    continue
                ctx = context("Opportunity", opportunity.name)
                if doc.reference_doctype in ("Lead", "Customer") and _party(ctx["doc"]) != (doc.reference_doctype, doc.reference_name):
                    continue
                if _company_matches(ctx, doc) and opposite_addresses(doc) & ctx["addresses"]:
                    matches.append(("Opportunity", opportunity.name, None, ctx["company"]))
        rfqs = frappe.get_all("Request for Quotation", filters={"docstatus": 1}, fields=["name"], limit_page_length=2001)
        if len(rfqs) > 2000:
            return
        for rfq in rfqs:
            if doc.reference_doctype in ("Lead", "Customer"):
                continue
            if not reference_matches(rfq.name, text):
                continue
            source = frappe.get_doc("Request for Quotation", rfq.name)
            suppliers = {row.supplier for row in source.suppliers if addresses(row.email_id) & opposite_addresses(doc)}
            if len(suppliers) != 1:
                continue
            supplier = next(iter(suppliers))
            if doc.reference_doctype == "Supplier" and doc.reference_name != supplier:
                continue
            ctx = context("Request for Quotation", rfq.name, supplier)
            if _company_matches(ctx, doc):
                matches.append(("Request for Quotation", rfq.name, supplier, source.company))
        if len(matches) != 1:
            return
        doctype, name, supplier, company = matches[0]
        # Lock and re-read before mutation in case a staff member linked the
        # email while the worker was performing its reference checks.
        locked = frappe.get_doc("Communication", communication, for_update=True)
        if locked.reference_doctype in set(DOCUMENT_TYPES) - {"Lead"} or locked.get("custom_deal_opportunity"):
            return
        if locked.reference_doctype != "Lead":
            locked.reference_doctype, locked.reference_name = doctype, name
        locked.ipsol_company = company
        if supplier:
            locked.custom_rfq_supplier = supplier
        else:
            locked.custom_deal_opportunity = name
        locked.save()
    finally:
        frappe.set_user(previous_user)


def sync_reference(doc, method=None):
    """Carry one unambiguous customer RFQ reference through sales documents."""
    if doc.doctype not in CUSTOMER_TYPES or doc.doctype in ("Lead", "Opportunity") or not doc.meta.has_field("custom_customer_rfq_number"):
        return
    references = set()
    for doctype, name in _parents(doc):
        if not frappe.db.exists(doctype, name):
            continue
        parent = frappe.get_doc(doctype, name)
        if parent.get("company") and doc.get("company") and parent.company != doc.company:
            continue
        if not frappe.has_permission(doctype, "read", doc=parent):
            continue
        if parent.get("custom_customer_rfq_number"):
            references.add(parent.custom_customer_rfq_number)
    # Orders covering multiple inquiries retain their line-level references;
    # displaying one arbitrary RFQ at the header would be misleading.
    if len(references) == 1:
        doc.custom_customer_rfq_number = next(iter(references))
    elif len(references) > 1:
        doc.custom_customer_rfq_number = None


@frappe.whitelist()
def analyze_response(doctype, name, communication, supplier=None):
    ctx = context(doctype, name, supplier)
    if ctx["side"] != "supplier":
        frappe.throw("Supplier response analysis is available in supplier conversations.")
    doc = _get_message(ctx, communication)
    from ipsol_rfq_manager.workflow_assistant import classify_text
    return classify_text(frappe.utils.strip_html(doc.content or ""))
