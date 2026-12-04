(() => {
if (!frappe.boot.ipsol_customer_conversation_app) return;
const customer = ["Lead","Sales Order","Delivery Note","Sales Invoice"];
const supplier = ["Supplier Quotation","Purchase Order","Purchase Receipt","Purchase Invoice"];
for (const dt of [...customer,...supplier]) {
    frappe.ui.form.on(dt,{refresh(frm){
        if(frm.is_new()) return;
        const label=customer.includes(dt)?"Customer Conversation":"Supplier Conversation";
        frm.add_custom_button(__(label),()=>open(frm,label));
    }});
}
function open(frm,label){
    const d=new frappe.ui.Dialog({title:label,size:"extra-large",fields:[{fieldname:"panel",fieldtype:"HTML"}]});
    const panel=d.fields_dict.panel.$wrapper;
    let offset=0,busy=false;
    const toolbar=$("<div class='d-flex mb-3' style='gap:8px'>").appendTo(panel);
    const button=(parent,label,fn)=> $("<button type='button' class='btn btn-default btn-sm'>").text(__(label)).on("click",fn).appendTo(parent);
    const list=$("<div>").appendTo(panel);
    const compose=(m,mode)=>{
        if(mode==="forward"){
            new frappe.views.CommunicationComposer({frm,doc:frm.doc,recipients:"",subject:"Fwd: "+(m.subject||""),message:$("<div>").text(m.plain||"").html().replace(/\n/g,"<br>")});
        }else if(m){
            frm.timeline.compose_mail(m,mode==="all");
        }else{
            new frappe.views.CommunicationComposer({frm,doc:frm.doc,recipients:frm.doc.contact_email||frm.doc.email_id||"",subject:frm.doctype+": "+frm.doc.name});
        }
    };
    button(toolbar,"Compose",()=>compose(null));
    button(toolbar,"Refresh",()=>load(true));
    const more=button(panel,"Load more",()=>load(false));
    async function load(reset){
        if(busy)return;busy=true;
        try{
            if(reset){offset=0;list.empty();}
            const r=await frappe.call({method:"ipsol_rfq_manager.document_conversations.headers",args:{doctype:frm.doctype,name:frm.doc.name,start:offset}});
            const rows=r.message||[];
            for(const m of rows){
                const card=$("<div class='border rounded p-3 mb-2'>").appendTo(list);
                $("<div class='font-weight-bold'>").text(m.subject||"(No subject)").appendTo(card);
                $("<div class='text-muted small'>").text([m.sender,m.sent_or_received,m.creation].join(" · ")).appendTo(card);
                const actions=$("<div class='d-flex mt-2' style='gap:6px'>").appendTo(card);
                const body=$("<div class='mt-2'>").appendTo(card).hide();
                let detail;
                async function get(){if(!detail){const r=await frappe.call({method:"ipsol_rfq_manager.document_conversations.message",args:{doctype:frm.doctype,name:frm.doc.name,communication:m.name}});detail=r.message;}return detail;}
                button(actions,"Open",async()=>{if(body.is(":visible")){body.hide();return;}const v=await get();body.empty().show();$("<div style='white-space:pre-wrap'>").text(new DOMParser().parseFromString(v.content||"","text/html").body.textContent).appendTo(body);for(const f of v.files||[]){$("<a class='d-block'>").text(f.file_name).on("click",()=>frappe.set_route("Form","File",f.name)).appendTo(body);}});
                for(const [label,mode] of [["Reply","reply"],["Reply All","all"],["Forward","forward"]])button(actions,label,async()=>{const v=await get();compose({...v,plain:new DOMParser().parseFromString(v.content||"","text/html").body.textContent},mode);});
            }
            offset+=rows.length;more.toggle(rows.length===50);
            if(!offset)$("<p class='text-muted'>").text("No directly linked emails.").appendTo(list);
        }finally{busy=false;}
    }
    d.show();load(true);
}
})();
