frappe.query_reports["Landed Cost Variance"] = {
    filters: [{fieldname: "from_date", label: __("Sheets from"), fieldtype: "Date",
               default: frappe.datetime.add_months(frappe.datetime.get_today(), -12)}],
    formatter(value, row, column, data, default_formatter) {
        value = default_formatter(value, row, column, data);
        if (column.fieldname === "cost_variance" && data && data.cost_variance > 0)
            value = `<span style="color: var(--red-600)">${value}</span>`;
        return value;
    },
};
