frappe.ui.form.on("Request for Quotation", {
    refresh(frm) {
        frm.add_custom_button(__("Email Quota"), async () => {
            const {message} = await frappe.call("ipsol_rfq_manager.monitor.quota");
            const d = new frappe.ui.Dialog({title: __("Email Quota - rolling hour"), fields: [{fieldtype:"HTML",fieldname:"stats"}]});
            const wrap = d.fields_dict.stats.$wrapper.empty();
            for (const row of message || []) {
                $("<h4>").text(row.domain).appendTo(wrap);
                $("<p>").text("RFQ attempts: " + row.rfq + " / " + row.rfq_limit + " | Available: " + row.available + " | Total attempts: " + row.total + " / " + row.domain_limit).appendTo(wrap);
            }
            d.show();
        }, __("Tools"));
        if (frm.doc.docstatus !== 0) return;
        frm.add_custom_button(__("Get All Suppliers by Group"), () => {
            frappe.prompt([{fieldname:"group",fieldtype:"Link",options:"Supplier Group",label:__("Supplier Group"),reqd:1}],
                async ({group}) => {
                    if (frm.__bulk_loading) return;
                    frm.__bulk_loading = true;
                    const name = frm.doc.name;
                    try {
                        const {message: rows} = await frappe.call({method:"ipsol_rfq_manager.supplier_selection.get_suppliers",args:{group},freeze:true,freeze_message:__("Fetching suppliers...")});
                        if (frm.doc.docstatus !== 0 || frm.doc.name !== name) return;
                        const existing = new Set((frm.doc.suppliers || []).map(r => r.supplier));
                        let added=0, missing=0;
                        for (const row of rows || []) {
                            if (existing.has(row.supplier)) continue;
                            frm.add_child("suppliers",row);
                            existing.add(row.supplier);
                            added++;
                            if (!row.send_email) missing++;
                        }
                        frm.refresh_field("suppliers");
                        if (added) frm.dirty();
                        frappe.msgprint(__("{0} added; {1} without valid email. Review before submission.",[added,missing]));
                    } finally { frm.__bulk_loading=false; }
                }, __("Bulk Supplier Selection"), __("Add"));
        }, __("Tools"));
    }
});
