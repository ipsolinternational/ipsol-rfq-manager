frappe.query_reports["Case Profitability"] = {
    filters: [
        {fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company",
         default: frappe.defaults.get_user_default("Company")},
        {fieldname: "from_date", label: __("From Date"), fieldtype: "Date",
         default: frappe.datetime.year_start()},
        {fieldname: "to_date", label: __("To Date"), fieldtype: "Date", default: frappe.datetime.get_today()},
        {fieldname: "case_no", label: __("Case No."), fieldtype: "Link", options: "Trade File"},
    ],
};
