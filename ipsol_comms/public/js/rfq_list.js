frappe.listview_settings["Request for Quotation"] = frappe.listview_settings["Request for Quotation"] || {};
(function(s){
    s.add_fields=[...new Set([...(s.add_fields||[]),"custom_unread_emails",
        "custom_emails_today","custom_ipsol_supplier_total","custom_ipsol_responded_suppliers",
        "custom_ipsol_reply_emails","custom_ipsol_cst_due","custom_ipsol_cst_status"])];
    const prior=s.onload;
    s.onload=function(list){
        if(prior)prior(list);
        list.page.add_inner_button(__("Team Dashboard"),()=>window.ipsolComms?.dashboard("Request for Quotation"));
    };
    const oldIndicator=s.get_indicator;
    s.get_indicator=function(doc){
        const total=Number(doc.custom_ipsol_supplier_total||0),replied=Number(doc.custom_ipsol_responded_suppliers||0);
        const unread=Number(doc.custom_unread_emails||0),emails=Number(doc.custom_ipsol_reply_emails||0);
        if(unread>0) return [__("{0}/{1} suppliers replied · {2} unread",[replied,total,unread]),"orange","custom_unread_emails,>,0"];
        if(doc.custom_ipsol_cst_due && String(doc.custom_ipsol_cst_due)<frappe.datetime.get_today() && doc.custom_ipsol_cst_status!=="Approved")
            return [__("CST overdue · {0}/{1} replied",[replied,total]),"red"];
        if(total>0) return [__("{0}/{1} replied · {2} emails",[replied,total,emails]),"blue"];
        return oldIndicator?oldIndicator(doc):null;
    };
})(frappe.listview_settings["Request for Quotation"]);
