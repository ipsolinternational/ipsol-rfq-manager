frappe.ui.form.on("Request for Quotation", {
    refresh(frm) {
        if (!window.ipsolComms) return;
        frm.add_custom_button(__("Fetch Suppliers (Multiple Groups)"), () => ipsolFetchSuppliers(frm), __("IPSOL Procurement"));
        if (!frm.is_new()) {
            frm.add_custom_button(__("Team Dashboard"), () =>
                window.ipsolComms.dashboard("Request for Quotation",frm.doc.company), __("Management"));
            frm.add_custom_button(__("Request Comparison Sheet"), () =>
                window.ipsolComms.assign("Request for Quotation",frm.doc.name), __("Management"));
            frm.add_custom_button(__("Email Dispatch Status"), () =>
                window.ipsolComms.dispatchMonitor(frm), __("IPSOL Procurement"));
            if (!frm.is_dirty()) window.ipsolComms.renderRFQ(frm);
        }
    }
});

function ipsolFetchSuppliers(frm) {
    if (frm.is_new()) { frappe.msgprint(__("Save the RFQ draft before selecting suppliers.")); return; }
    if (frm.doc.docstatus !== 0) { frappe.msgprint(__("Supplier selection is available on draft RFQs.")); return; }
    const dlg = new frappe.ui.Dialog({title:__("Find Suppliers by Multiple Product Groups"),size:"large",
        fields:[
            {fieldtype:"MultiSelectList",fieldname:"groups",label:__("Supplier Groups"),reqd:1,
                get_data:q=>frappe.db.get_link_options("Supplier Group",q)},
            {fieldtype:"MultiSelectList",fieldname:"countries",label:__("Countries"),
                get_data:q=>frappe.db.get_link_options("Country",q)},
            {fieldtype:"Select",fieldname:"business_type",label:__("Business Classification"),
                options:"\nManufacturer\nTrader\nStockist\nManufacturer & Trader"},
            {fieldtype:"Select",fieldname:"verification",label:__("Verification"),
                options:"\nVerified\nPreferred\nUnverified"},
        ],primary_action_label:__("Fetch and Add Suppliers"),primary_action:async(v)=>{
            const groups=(v.groups||[]).map(x=>typeof x==="object"?x.value:x);
            const countries=(v.countries||[]).map(x=>typeof x==="object"?x.value:x);
            try{
                const data=await window.ipsolComms.call("suppliers.fetch_suppliers",{rfq:frm.doc.name,
                    groups:JSON.stringify(groups),countries:JSON.stringify(countries),
                    business_type:v.business_type,verification:v.verification});
                const known=new Set((frm.doc.suppliers||[]).map(x=>x.supplier));
                let added=0;
                for(const s of data){
                    if(known.has(s.supplier))continue;
                    const row=frm.add_child("suppliers");
                    row.supplier=s.supplier;
                    row.supplier_name=s.supplier_name;
                    row.email_id=s.email_id;
                    row.contact=s.contact;
                    row.send_email=s.send_email;
                    known.add(s.supplier);added++;
                }
                frm.refresh_field("suppliers");
                dlg.hide();
                frappe.msgprint(__("Added {0} suppliers (duplicates skipped). Review selections and outgoing sender before saving/submitting.",[added]));
            }catch(e){frappe.msgprint(__("Cannot fetch suppliers. Verify selected groups, permissions and supplier classification."));}
        }
    }); dlg.show();
}
