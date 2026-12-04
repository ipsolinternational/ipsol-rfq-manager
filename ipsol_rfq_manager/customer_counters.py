import frappe
from frappe.utils import getdate, today
from ipsol_rfq_manager.customer_conversations import linked_filters

def sync_customer(opportunity):
    if not frappe.db.exists("Opportunity", opportunity):
        return
    quotations = frappe.get_all("Quotation", filters={"opportunity":opportunity}, pluck="name")
    unique = {}
    for filters in linked_filters(opportunity, quotations):
        filters.update({"communication_medium":"Email","sent_or_received":"Received"})
        for row in frappe.get_all("Communication", filters=filters, fields=["name","sender","creation","reference_doctype","custom_customer_read"]):
            sender = (row.sender or "").lower()
            if row.reference_doctype == "Request for Quotation" or any(domain in sender for domain in ("@ipsol-intl.com","@ngt-fzco.ae")):
                continue
            unique[row.name] = row
    values = {"custom_unread_emails":sum(not r.custom_customer_read for r in unique.values()),
              "custom_emails_today":sum(getdate(r.creation)==getdate(today()) for r in unique.values()),
              "custom_last_email_received":max((r.creation for r in unique.values()),default=None)}
    for dt, names in (("Opportunity",[opportunity]),("Quotation",quotations)):
        meta = frappe.get_meta(dt)
        update = {k:v for k,v in values.items() if meta.has_field(k)}
        if update:
            for name in names:
                frappe.db.set_value(dt,name,update,update_modified=False)

def sync_supplier(opportunity):
    meta = frappe.get_meta("Request for Quotation")
    links = [f.fieldname for f in meta.fields if f.fieldtype == "Link" and f.options == "Opportunity"]
    rfqs = set()
    for field in links:
        rfqs.update(frappe.get_all("Request for Quotation", filters={field:opportunity,"docstatus":["<",2]}, pluck="name"))
    total = 0
    for rfq in rfqs:
        rows = frappe.get_all("Communication", filters={"reference_doctype":"Request for Quotation","reference_name":rfq,"communication_medium":"Email","sent_or_received":"Received"}, fields=["sender","custom_rfq_read"])
        count = sum(not r.custom_rfq_read for r in rows if not any(d in (r.sender or "").lower() for d in ("@ipsol-intl.com","@ngt-fzco.ae")))
        total += count
        if meta.has_field("custom_unread_emails"):
            frappe.db.set_value("Request for Quotation",rfq,"custom_unread_emails",count,update_modified=False)
    if frappe.get_meta("Opportunity").has_field("custom_supplier_unread"):
        frappe.db.set_value("Opportunity",opportunity,"custom_supplier_unread",total,update_modified=False)

def communication_changed(doc, method=None):
    if not frappe.conf.get("ipsol_v13_customer_counters"):
        return
    if doc.communication_medium != "Email":
        return
    if doc.reference_doctype == "Request for Quotation" and doc.reference_name:
        rfq = frappe.get_doc("Request for Quotation",doc.reference_name)
        for field in rfq.meta.fields:
            if field.fieldtype == "Link" and field.options == "Opportunity" and rfq.get(field.fieldname):
                frappe.enqueue(sync_supplier, opportunity=rfq.get(field.fieldname), enqueue_after_commit=True)
        return
    opportunity = doc.get("custom_deal_opportunity")
    if doc.reference_doctype == "Opportunity":
        opportunity = doc.reference_name
    elif doc.reference_doctype == "Quotation" and doc.reference_name:
        opportunity = frappe.db.get_value("Quotation",doc.reference_name,"opportunity") or opportunity
    if opportunity:
        frappe.enqueue(sync_customer, opportunity=opportunity, enqueue_after_commit=True)


def reconcile():
    if not frappe.conf.get("ipsol_v13_customer_counters"):
        return
    from frappe.utils import add_days
    names = frappe.get_all("Opportunity", filters={"modified":[">=",add_days(today(),-180)]}, pluck="name", order_by="modified desc", limit_page_length=500)
    for name in names:
        frappe.enqueue(sync_customer, opportunity=name, queue="default")
        frappe.enqueue(sync_supplier, opportunity=name, queue="default")
