frappe.listview_settings["Opportunity"] = frappe.listview_settings["Opportunity"] || {};
(function(s){
    s.add_fields=[...new Set([...(s.add_fields||[]),"custom_customer_rfq_number",
        "custom_customer_quotation_deadline","custom_unread_emails","custom_emails_today"])];
    const prior=s.onload;
    s.onload=function(list){
        if(prior)prior(list);
        list.page.add_inner_button(__("Team Dashboard"),()=>window.ipsolComms?.dashboard("Opportunity"));
    };
    const originalIndicator=s.get_indicator;
    s.get_indicator=function(doc){
        const unread=Number(doc.custom_unread_emails||0);
        const due=textDue(doc.custom_customer_quotation_deadline);
        if(unread>0) return [__("{0} unread · {1} today",[unread,doc.custom_emails_today||0]),"orange","custom_unread_emails,>,0"];
        if(due===frappe.datetime.get_today()) return [__("Quotation due today"),"orange"];
        if(due && due<frappe.datetime.get_today() && !["Closed","Converted","Lost"].includes(doc.status))
            return [__("Customer quotation overdue"),"red"];
        return originalIndicator?originalIndicator(doc):null;
    };
    function textDue(v){return String(v||"").slice(0,10);}
})(frappe.listview_settings["Opportunity"]);
