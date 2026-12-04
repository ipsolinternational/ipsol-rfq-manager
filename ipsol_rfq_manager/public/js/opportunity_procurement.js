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

frappe.ui.form.on("Opportunity", {
    refresh(frm) {
        if (frm.is_new()) return;
        frm.add_custom_button(__("Compare and Create Quotation"), async () => {
            const r = await frappe.call({method:"ipsol_rfq_manager.opportunity_procurement.compare_items",args:{opportunity:frm.doc.name},freeze:true});
            const rows = r.message || [];
            if (!rows.length) return frappe.msgprint(__("No submitted supplier offers."));
            const d = new frappe.ui.Dialog({title:__("Select Supplier Offer Items"),size:"extra-large",fields:[
                {fieldname:"currency",label:"Quotation Currency",fieldtype:"Link",options:"Currency",reqd:1,default:rows[0].currency},
                {fieldname:"markup",label:"Cost Markup (%)",fieldtype:"Select",options:"10\n20\n30\n40\n50\n60\n70\n80\n90\n100",default:"30",reqd:1},
                ...["freight","insurance","customs_duty","additional_customs_duty","regulatory_duty","nonrecoverable_tax","clearing","port","transport","banking","other"].map(k=>({fieldname:k,label:k.replace(/_/g," "),fieldtype:"Currency",default:0})),
                {fieldname:"comparison",fieldtype:"HTML"}
            ],primary_action_label:__("Prepare Customer Quotation"),primary_action:async values=>{
                const selections = d.fields_dict.comparison.$wrapper.find("input:checked").map((i,e)=>e.value).get();
                if (!selections.length) return frappe.msgprint(__("Select at least one item."));
                const result = await frappe.call({method:"ipsol_rfq_manager.opportunity_procurement.create_customer_quotation",args:{opportunity:frm.doc.name,selections:JSON.stringify(selections),markup:values.markup,currency:values.currency,expense_breakdown:JSON.stringify(Object.fromEntries(["freight","insurance","customs_duty","additional_customs_duty","regulatory_duty","nonrecoverable_tax","clearing","port","transport","banking","other"].map(k=>[k,values[k]||0]))),overrides:JSON.stringify(Object.fromEntries(d.fields_dict.comparison.$wrapper.find("input:checked").map((i,e)=>{const v=$(e).closest("tr").find(".ipsol-markup").val();return v===""?null:[[e.value,Number(v)]];}).get().filter(x=>x)))},freeze:true});
                if (result.message) {d.hide();frappe.model.sync(result.message);frappe.set_route("Form","Quotation",result.message.name);}
            }});
            const table = $("<table class='table table-bordered'>").appendTo(d.fields_dict.comparison.$wrapper.empty());
            const head = $("<tr>").appendTo(table);
            ["Select","RFQ","Item","Supplier","Qty","UOM","Currency","Rate","Comparison","Markup override (%)"].forEach(x=>$("<th>").text(x).appendTo(head));
            rows.forEach(o=>{
                const tr=$("<tr>").appendTo(table);
                $("<input type='checkbox'>").val(o.item_row).appendTo($("<td>").appendTo(tr));
                [o.rfq,o.item_code,o.supplier,o.qty,o.uom,o.currency,o.rate].forEach(x=>$("<td>").text(x==null?"":x).appendTo(tr));
                $("<td>").text(o.lowest_comparable?"Lowest comparable":"").appendTo(tr);
                $("<input type='number' min='0' max='100' class='form-control ipsol-markup' placeholder='Default'>").appendTo($("<td>").appendTo(tr));
            });
            d.show();
        },__("Procurement"));
    }
});

frappe.ui.form.on("Opportunity", {
    refresh(frm) {
        if (frm.is_new()) return;
        frm.add_custom_button(__("Export Supplier Comparison"), () => {
            window.open("/api/method/ipsol_rfq_manager.opportunity_procurement.export_comparison?opportunity="+encodeURIComponent(frm.doc.name), "_blank");
        }, __("Procurement"));
    }
});
