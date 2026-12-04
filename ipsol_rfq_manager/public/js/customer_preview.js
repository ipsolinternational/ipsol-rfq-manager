function ipsol_fast_preview(frm) {
    const d = new frappe.ui.Dialog({title:"Fast Customer Email Preview",size:"extra-large",fields:[{fieldname:"list",fieldtype:"HTML"}]});
    const area=d.fields_dict.list.$wrapper;
    let start=0, busy=false;
    const load=async(reset=false)=>{
        if(busy)return;
        busy=true;
        try{
            if(reset){start=0;area.empty();}
            const {message:m}=await frappe.call({method:"ipsol_rfq_manager.customer_conversations.headers",args:{doctype:frm.doctype,name:frm.doc.name,start}});
            area.find(".ipsol-more").remove();
            for(const r of m.rows){
                const tile=$("<details class='border rounded p-2 mb-2'>").appendTo(area);
                $("<summary>").text((r.custom_customer_read?"":"Unread | ")+(r.subject||"(No subject)")+" | "+r.sender+" | "+r.creation).appendTo(tile);
                const body=$("<div>").appendTo(tile);
                tile.on("toggle",async()=>{
                    if(!tile.prop("open")||tile.data("loaded"))return;
                    const {message:v}=await frappe.call({method:"ipsol_rfq_manager.customer_conversations.message",args:{doctype:frm.doctype,name:frm.doc.name,communication:r.name}});
                    body.empty();
                    const parsed=new DOMParser().parseFromString(v.content||"","text/html");
                    $("<div style='white-space:pre-wrap'>").text(parsed.body.textContent).appendTo(body);
                    (v.files||[]).forEach(f=>$("<a href='#'>").text(f.file_name).on("click",e=>{e.preventDefault();frappe.set_route("Form","File",f.name);}).appendTo($("<p>").appendTo(body)));
                    if(r.sent_or_received==="Received"){
                        let read=Boolean(Number(r.custom_customer_read));
                        const toggle=$("<button class='btn btn-default btn-xs'>").text(read?"Mark unread":"Mark read").appendTo(body);
                        toggle.on("click",async()=>{
                            const result=await frappe.call({method:"ipsol_rfq_manager.customer_conversations.set_read",args:{doctype:frm.doctype,name:frm.doc.name,communication:r.name,read:read?0:1}});
                            read=Boolean(Number(result.message.read));
                            toggle.text(read?"Mark unread":"Mark read");
                            tile.children("summary").text((read?"":"Unread | ")+(r.subject||"(No subject)")+" | "+r.sender+" | "+r.creation);
                        });
                    }
                    tile.data("loaded",true);
                });
            }
            start+=m.rows.length;
            if(m.has_more)$("<button class='btn btn-default ipsol-more'>Load more</button>").appendTo(area).on("click",()=>load());
        }finally{busy=false;}
    };
    d.set_secondary_action_label("Refresh");
    d.set_secondary_action(()=>load(true));
    d.show();load(true);
    const timer=setInterval(async()=>{
        if(document.hidden||busy||!d.$wrapper.is(":visible")||area.find("details[open]").length)return;
        if(start>50)return;
        try{
            const {message:m}=await frappe.call({method:"ipsol_rfq_manager.customer_conversations.headers",args:{doctype:frm.doctype,name:frm.doc.name,start:0}});
            const newest=m.rows[0]?.name||"";
            if(newest!==area.data("newest")){await load(true);area.data("newest",newest);}
        }catch(e){console.warn("Customer preview refresh failed",e);}
    },30000);
    d.$wrapper.one("hidden.bs.modal",()=>clearInterval(timer));
}
["Opportunity","Quotation"].forEach(dt=>frappe.ui.form.on(dt,{refresh(frm){
    if(frm.is_new())return;
    frm.add_custom_button("Fast Email Preview",()=>ipsol_fast_preview(frm),"Communication");
    if(dt==="Quotation"&&frm.doc.docstatus===1){
        frm.add_custom_button("Prepare Sales Order",async()=>{
            const r=await frappe.call({method:"ipsol_rfq_manager.order_integration.prepare_sales_order",args:{quotation:frm.doc.name},freeze:true});
            frappe.model.sync(r.message);frappe.set_route("Form","Sales Order",r.message.name);
        },"Procurement");
    }
}}));
frappe.ui.form.on("IPSOL Confidential Costing",{refresh(frm){
    if(frm.is_new())return;
    frm.add_custom_button("Prepare Purchase Order",()=>{
        frappe.prompt([{fieldname:"supplier_quotation",label:"Selected Supplier Quotation",fieldtype:"Link",options:"Supplier Quotation",reqd:1}],async v=>{
            const r=await frappe.call({method:"ipsol_rfq_manager.order_integration.prepare_purchase_order",args:{costing:frm.doc.name,supplier_quotation:v.supplier_quotation},freeze:true});
            frappe.model.sync(r.message);frappe.set_route("Form","Purchase Order",r.message.name);
        },"Prepare Purchase Order","Prepare");
    });
}});
