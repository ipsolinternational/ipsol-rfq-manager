frappe.listview_settings["Request for Quotation"] = frappe.listview_settings["Request for Quotation"] || {};
(function(s){
    const prior=s.onload;
    s.onload=function(list){
        if(prior)prior(list);
        list.page.add_inner_button(__("Team Dashboard"),()=>window.ipsolComms?.dashboard("Request for Quotation"));
    };
})(frappe.listview_settings["Request for Quotation"]);
