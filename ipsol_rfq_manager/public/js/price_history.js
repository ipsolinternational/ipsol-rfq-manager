frappe.ui.form.on("IPSOL Supplier Price Intelligence", {
    refresh(frm) {
        const area=frm.fields_dict.instructions.$wrapper.empty();
        $("<p>").text("Search submitted supplier quotations by item, company and date.").appendTo(area);
        const d=new frappe.ui.Dialog({title:"Supplier Price History",size:"extra-large",fields:[
            {fieldname:"items",label:"Item codes (one per line)",fieldtype:"Small Text",reqd:1},
            {fieldname:"company",label:"Company",fieldtype:"Link",options:"Company"},
            {fieldname:"supplier",label:"Supplier",fieldtype:"Link",options:"Supplier"},
            {fieldname:"from_date",label:"From",fieldtype:"Date"},
            {fieldname:"to_date",label:"To",fieldtype:"Date"},
            {fieldname:"results",fieldtype:"HTML"}
        ],primary_action_label:"Search",primary_action:async v=>{
            const args={...v,items:JSON.stringify(v.items.split(/\n/).map(x=>x.trim()).filter(Boolean))};delete args.results;
            const r=await frappe.call({method:"ipsol_rfq_manager.price_history.search",args,freeze:true});
            const out=d.fields_dict.results.$wrapper.empty();
            $("<button type='button' class='btn btn-default mb-2'>").text("Export Excel").on("click",()=>window.open("/api/method/ipsol_rfq_manager.price_history.export?"+$.param(args),"_blank")).appendTo(out);
            const cols=["item_code","supplier","company","transaction_date","name","rfq","qty","uom","currency","rate","incoterm","valid_till"];
            const t=$("<table class='table table-bordered'>").appendTo(out),h=$("<tr>").appendTo(t);
            cols.forEach(k=>$("<th>").text(k.replace(/_/g," ")).appendTo(h));
            (r.message||[]).forEach(row=>{const tr=$("<tr>").appendTo(t);cols.forEach(k=>$("<td>").text(row[k]??"").appendTo(tr));});
        }});
        $("<button type='button' class='btn btn-primary'>").text("Search Price History").on("click",()=>d.show()).appendTo(area);
    }
});
