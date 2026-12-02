frappe.ui.form.on("Request for Quotation", {
    refresh(frm) {
        if (frm.doc.docstatus !== 0) return;
        frm.add_custom_button(__("Get All Suppliers by Group"), () => {
            frappe.prompt([{fieldname:"group",fieldtype:"Link",options:"Supplier Group",label:__("Supplier Group"),reqd:1}],
                async ({group}) => {
                    if (frm.__bulk_loading) return;
                    frm.__bulk_loading = true;
                    try {
                        const existing = new Set((frm.doc.suppliers || []).map(r => r.supplier));
                        let last = "", added = 0;
                        while (true) {
                            const page = await frappe.db.get_list("Supplier", {
                                filters:{supplier_group:group,disabled:0,prevent_rfqs:0,name:[">",last]},
                                fields:["name","supplier_name"],order_by:"name asc",limit:100
                            });
                            if (!page.length) break;
                            for (const s of page) {
                                if (existing.has(s.name)) continue;
                                const {message:d} = await frappe.call({
                                    method:"erpnext.accounts.party.get_party_details",
                                    args:{party:s.name,party_type:"Supplier",company:frm.doc.company}
                                });
                                if (frm.doc.docstatus !== 0) return;
                                frm.add_child("suppliers",{supplier:s.name,supplier_name:s.supplier_name,
                                    contact:d?.contact_person,email_id:d?.contact_email,send_email:d?.contact_email?1:0});
                                existing.add(s.name); added++;
                            }
                            last = page[page.length-1].name;
                        }
                        frappe.msgprint(__("{0} suppliers added. Review email addresses before submission.",[added]));
                    } finally {
                        frm.__bulk_loading=false; frm.refresh_field("suppliers"); frm.dirty();
                    }
                }, __("Bulk Supplier Selection"), __("Add"));
        }, __("Tools"));
    }
});
