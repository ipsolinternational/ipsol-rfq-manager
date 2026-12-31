frappe.listview_settings["IPSOL Agent Question"] = {
    add_fields: ["status", "kind"],
    filters: [["status", "!=", "Done"]],
    get_indicator(doc) {
        if (doc.status === "Open") return [__("Waiting for you"), "red", "status,=,Open"];
        if (doc.status === "Answered") return [__("Claude is acting"), "orange", "status,=,Answered"];
        return [__("Done"), "green", "status,=,Done"];
    },
};
