frappe.ui.form.on("Opportunity", {
    refresh(frm) {
        if (frm.is_new()) return;
        frm.add_custom_button(__("Supplier Offers"), async () => {
            const r = await frappe.call({method:"ipsol_rfq_manager.opportunity_procurement.supplier_offers", args:{opportunity:frm.doc.name}, freeze:true});
            const data = r.message || {};
            const offers = data.offers || [];
            const d = new frappe.ui.Dialog({title:__("Opportunity Supplier Offers"), size:"extra-large", fields:[{fieldname:"offers",fieldtype:"HTML"}]});
            const area = d.fields_dict.offers.$wrapper.empty();
            $("<p>").text((data.rfqs || []).length+" RFQs | "+offers.length+" offers | "+offers.filter(x=>x.docstatus===0).length+" drafts").appendTo(area);
            const table = $("<table class='table table-bordered'>").appendTo(area);
            const head = $("<tr>").appendTo(table);
            ["Quotation","Supplier","Company","Currency","Total","Status"].forEach(x=>$("<th>").text(x).appendTo(head));
            offers.forEach(o=>{
                const tr = $("<tr>").appendTo(table);
                $("<a href='#'>").text(o.name).on("click",e=>{e.preventDefault();d.hide();frappe.set_route("Form","Supplier Quotation",o.name);}).appendTo($("<td>").appendTo(tr));
                [o.supplier,o.company,o.currency,o.docstatus===1?o.grand_total:"Pending",o.docstatus===1?"Submitted":"Draft"].forEach(x=>$("<td>").text(x==null?"":x).appendTo(tr));
            });
            d.show();
        }, __("Procurement"));
    }
});
