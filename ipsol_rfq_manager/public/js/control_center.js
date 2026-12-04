frappe.ui.form.on("Opportunity",{refresh(frm){
    if(frm.is_new())return;
    frm.add_custom_button(__("Control Center"),async()=>{
        const r=await frappe.call({method:"ipsol_rfq_manager.control_center.overview",args:{opportunity:frm.doc.name},freeze:true});
        const v=r.message;
        const d=new frappe.ui.Dialog({title:"Opportunity Control Center",size:"extra-large",fields:[{fieldname:"view",fieldtype:"HTML"}]});
        const area=d.fields_dict.view.$wrapper;
        $("<h5>").text(v.inquiry_items+" inquiry items · "+v.rfqs.length+" RFQs · "+v.offers.length+" supplier offers").appendTo(area);
        $("<h5 class='mt-3'>").text("RFQ line coverage").appendTo(area);
        const t=$("<table class='table table-bordered'>").appendTo(area);
        const h=$("<tr>").appendTo(t);["RFQ","Item","Eligible offers","Compliant offers"].forEach(x=>$("<th>").text(x).appendTo(h));
        v.coverage.forEach(x=>{const tr=$("<tr>").appendTo(t);[x.rfq,x.item_code,x.suppliers,x.compliant].forEach(y=>$("<td>").text(y).appendTo(tr));});
        $("<h5>").text("Customer Quotations").appendTo(area);
        v.quotations.forEach(q=>{
            const row=$("<div class='d-flex align-items-center mb-2' style='gap:10px'>").appendTo(area);
            $("<a>").text(q.name).on("click",()=>{d.hide();frappe.set_route("Form","Quotation",q.name);}).appendTo(row);
            $("<span>").text(q.status+" · "+q.currency+" "+q.grand_total).appendTo(row);
            if(q.docstatus===0)$("<button type='button' class='btn btn-default btn-sm'>").text("Submit").on("click",()=>frappe.confirm("Submit "+q.name+"?",async()=>{await frappe.call({method:"ipsol_rfq_manager.control_center.submit_quotation",args:{opportunity:frm.doc.name,quotation:q.name},freeze:true});d.hide();frm.reload_doc();})).appendTo(row);
        });
        d.show();
    },__("Procurement"));
}});
