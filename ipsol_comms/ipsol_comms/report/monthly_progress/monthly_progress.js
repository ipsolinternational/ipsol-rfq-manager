frappe.query_reports["Monthly Progress"] = {
    filters: [
        {fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", reqd: 1,
         default: frappe.defaults.get_user_default("Company")},
        {fieldname: "from_date", label: __("From Date"), fieldtype: "Date", reqd: 1,
         default: frappe.datetime.add_months(frappe.datetime.month_start(), -11)},
        {fieldname: "to_date", label: __("To Date"), fieldtype: "Date", reqd: 1,
         default: frappe.datetime.get_today()},
    ],
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (["net_profit", "profit_to_date"].includes(column.fieldname) && data && data[column.fieldname] < 0) {
            value = `<span style="color: var(--red-600)">${value}</span>`;
        }
        return value;
    },
};
