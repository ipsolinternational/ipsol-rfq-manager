import frappe

@frappe.whitelist()
def search(items, company=None, supplier=None, from_date=None, to_date=None):
    items = frappe.parse_json(items)
    if not isinstance(items, list) or not items or len(items) > 100 or any(not isinstance(i,str) for i in items):
        frappe.throw("Select 1 to 100 item codes.")
    filters = {"docstatus": 1}
    if company: filters["company"] = company
    if supplier: filters["supplier"] = supplier
    if from_date and to_date: filters["transaction_date"] = ["between", [from_date,to_date]]
    elif from_date: filters["transaction_date"] = [">=",from_date]
    elif to_date: filters["transaction_date"] = ["<=",to_date]
    parents = frappe.get_all("Supplier Quotation Item", filters={"item_code":["in",items],"parenttype":"Supplier Quotation","docstatus":1}, pluck="parent")
    if not parents: return []
    filters["name"] = ["in",sorted(set(parents))]
    offers = frappe.get_list("Supplier Quotation",filters=filters,fields=["name","supplier","company","transaction_date","currency","incoterm","valid_till"],limit_page_length=501,order_by="transaction_date desc, name desc")
    if len(offers)>500: frappe.throw("Narrow the date range or supplier filter to 500 quotations.")
    result=[]
    for offer in offers:
        doc=frappe.get_doc("Supplier Quotation",offer.name)
        doc.check_permission("read")
        for row in doc.items:
            if row.item_code in items:
                result.append(dict(offer, item_code=row.item_code, qty=row.qty, uom=row.uom, rate=row.rate, rfq=row.get("request_for_quotation")))
    return result

@frappe.whitelist()
def export(items, company=None, supplier=None, from_date=None, to_date=None):
    from frappe.utils.xlsxutils import make_xlsx
    rows=search(items,company,supplier,from_date,to_date)
    cols=["item_code","supplier","company","transaction_date","name","rfq","qty","uom","currency","rate","incoterm","valid_till"]
    out=make_xlsx([cols]+[[r.get(k) for k in cols] for r in rows],"Price History")
    frappe.response.update({"filename":"Supplier Price History.xlsx","filecontent":out.getvalue(),"type":"binary"})
