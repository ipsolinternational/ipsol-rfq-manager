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
            ["xlsx","pdf"].forEach(format=>$("<button type='button' class='btn btn-default btn-sm mr-2 mb-2'>").text("Export "+format.toUpperCase()).on("click",()=>window.open("/api/method/ipsol_rfq_manager.opportunity_procurement.export_offers?opportunity="+encodeURIComponent(frm.doc.name)+"&format="+format,"_blank")).appendTo(area));
            const table = $("<table class='table table-bordered'>").appendTo(area);
            const head = $("<tr>").appendTo(table);
            ["Quotation","Supplier","Company","Currency","Total","Incoterm","Delivery","Rating","Validity","Status"].forEach(x=>$("<th>").text(x).appendTo(head));
            offers.forEach(o=>{
                const tr = $("<tr>").appendTo(table);
                $("<a href='#'>").text(o.name).on("click",e=>{e.preventDefault();d.hide();frappe.set_route("Form","Supplier Quotation",o.name);}).appendTo($("<td>").appendTo(tr));
                [o.supplier,o.company,o.currency,o.docstatus===1?o.grand_total:"Pending",o.incoterm,o.delivery,o.rating,o.valid_till,o.docstatus===1?"Submitted":"Draft"].forEach(x=>$("<td>").text(x==null?"":x).appendTo(tr));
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
                {fieldname:"profit_method",label:"Profit Method",fieldtype:"Select",options:"markup\nmargin",default:"markup"},
                {fieldname:"markup",label:"Profit (%)",fieldtype:"Float",default:15,reqd:1},
                ...["freight","insurance","customs_duty","additional_customs_duty","regulatory_duty","nonrecoverable_tax","clearing","port","transport","banking","other"].map(k=>({fieldname:k,label:k.replace(/_/g," "),fieldtype:"Currency",default:0})),
                {fieldname:"comparison",fieldtype:"HTML"}
            ],primary_action_label:__("Prepare Customer Quotation"),primary_action:async values=>{
                const selections = d.fields_dict.comparison.$wrapper.find("input:checked").map((i,e)=>e.value).get();
                if (!selections.length) return frappe.msgprint(__("Select at least one item."));
                const result = await frappe.call({method:"ipsol_rfq_manager.opportunity_procurement.create_customer_quotation",args:{opportunity:frm.doc.name,selections:JSON.stringify(selections),markup:values.markup,profit_method:values.profit_method,currency:values.currency,expense_breakdown:JSON.stringify(Object.fromEntries(["freight","insurance","customs_duty","additional_customs_duty","regulatory_duty","nonrecoverable_tax","clearing","port","transport","banking","other"].map(k=>[k,values[k]||0]))),overrides:JSON.stringify(Object.fromEntries(d.fields_dict.comparison.$wrapper.find("input:checked").map((i,e)=>{const v=$(e).closest("tr").find(".ipsol-markup").val();return v===""?null:[[e.value,Number(v)]];}).get().filter(x=>x)))},freeze:true});
                if (result.message) {d.hide();frappe.model.sync(result.message);frappe.set_route("Form","Quotation",result.message.name);}
            }});
            const area = d.fields_dict.comparison.$wrapper.empty();
            const toolbar = $("<div class='mb-3'>").appendTo(area);
            const filter = $("<select class='form-control mb-2'>").appendTo(toolbar);
            $("<option>").val("").text("All suppliers").appendTo(filter);
            [...new Set(rows.map(r=>r.supplier))].sort().forEach(s=>$("<option>").val(s).text(s).appendTo(filter));
            const search = $("<input class='form-control mb-2' placeholder='Search item or RFQ'>").appendTo(toolbar);
            const table = $("<table class='table table-bordered'>").appendTo(area);
            const key = r=>JSON.stringify([r.rfq,r.rfq_item]);
            function choose(r, checked) {
                if (checked) table.find("input[type=checkbox]").each((i,e)=>{if($(e).data("key")===key(r)) e.checked=false;});
                table.find("input[type=checkbox]").filter((i,e)=>e.value===r.item_row).prop("checked",checked);
            }
            function applyFilter(){table.find("tr[data-offer]").each((i,e)=>{const r=$(e).data("offer");$(e).toggle((!filter.val()||r.supplier===filter.val())&&[r.item_code,r.rfq,r.description].join(" ").toLowerCase().includes(search.val().toLowerCase()));});}
            filter.on("change",applyFilter); search.on("input",applyFilter);
            function bulk(label,fn){$("<button type='button' class='btn btn-default btn-sm mr-2'>").text(label).on("click",fn).appendTo(toolbar);}
            bulk("Select all visible",()=>{if(!filter.val())return frappe.msgprint("Choose one supplier first.");table.find("tr[data-offer]:visible").each((i,e)=>{const r=$(e).data("offer");if(r.rate>0&&r.rfq_item&&!r.expired&&r.technical_compliance!=="Rejected")choose(r,true);});});
            bulk("Select lowest comparable",()=>{table.find("tr[data-offer]:visible").each((i,e)=>{const r=$(e).data("offer");if(r.lowest_comparable&&!r.expired&&r.technical_compliance!=="Rejected")choose(r,true);});});
            bulk("Select recommended",()=>{table.find("tr[data-offer]:visible").each((i,e)=>{const r=$(e).data("offer");if(r.recommended)choose(r,true);});});
            bulk("Clear selection",()=>table.find("input[type=checkbox]").prop("checked",false));
            const head = $("<tr>").appendTo(table);
            ["Select","RFQ","Item","Supplier","Qty","UOM","Currency","Rate","USD equivalent","Deviation %","Comparison","Markup override (%)"].forEach(x=>$("<th>").text(x).appendTo(head));
            rows.forEach(o=>{
                const tr=$("<tr data-offer='1'>").data("offer",o).appendTo(table);
                $("<input type='checkbox'>").val(o.item_row).data("key",key(o)).prop("disabled",!o.rfq_item||o.rate<=0||o.expired||o.technical_compliance==="Rejected").on("change",e=>choose(o,e.target.checked)).appendTo($("<td>").appendTo(tr));
                [o.rfq,o.item_code,o.supplier,o.qty,o.uom,o.currency,o.rate,o.normalized_rate==null?"":Number(o.normalized_rate).toFixed(2),o.deviation_pct].forEach(x=>$("<td>").text(x==null?"":x).appendTo(tr));
                $("<td>").text(o.expired?"Expired":o.technical_compliance==="Rejected"?"Rejected":o.recommended?"Recommended":o.lowest_comparable?"Lowest comparable":"").appendTo(tr);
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
