import frappe
from ipsol_rfq_manager.opportunity_procurement import supplier_offers, compare_items

@frappe.whitelist()
def overview(opportunity):
    opp = frappe.get_doc("Opportunity", opportunity)
    opp.check_permission("read")
    data = supplier_offers(opportunity)
    rows = compare_items(opportunity)
    coverage = []
    for name in data["rfqs"]:
        rfq = frappe.get_doc("Request for Quotation", name)
        rfq.check_permission("read")
        for item in rfq.items:
            offers = [r for r in rows if r["rfq"] == name and r["rfq_item"] == item.name and r["rate"] > 0 and not r.get("expired") and r.get("technical_compliance") != "Rejected"]
            coverage.append({"rfq":name,"item_code":item.item_code,"rfq_item":item.name,"suppliers":len({r["supplier"] for r in offers}),"compliant":len({r["supplier"] for r in offers if r.get("technical_compliance")=="Compliant"})})
    quotations = frappe.get_list("Quotation",filters={"opportunity":opportunity,"docstatus":["<",2]},fields=["name","docstatus","status","currency","grand_total"],limit_page_length=0)
    return {"inquiry_items":len(opp.items),"rfqs":data["rfqs"],"offers":data["offers"],"coverage":coverage,"quotations":quotations}

@frappe.whitelist()
def submit_quotation(opportunity, quotation):
    frappe.get_doc("Opportunity",opportunity).check_permission("read")
    doc=frappe.get_doc("Quotation",quotation)
    doc.check_permission("submit")
    if doc.opportunity != opportunity or doc.docstatus != 0:
        frappe.throw("Select a draft quotation linked to this Opportunity.")
    doc.submit()
    return {"name":doc.name,"status":doc.status}
