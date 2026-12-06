frappe.listview_settings["Opportunity"] = frappe.listview_settings["Opportunity"] || {};
(function(s){
    const prior=s.onload;
    s.onload=function(list){
        if(prior)prior(list);
        list.page.add_inner_button(__("Team Dashboard"),()=>window.ipsolComms?.dashboard("Opportunity"));
    };
})(frappe.listview_settings["Opportunity"]);
