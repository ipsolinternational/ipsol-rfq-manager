const HIST = "ipsol_comms.services.history_import.";
frappe.ui.form.on("IPSOL Accounting Import", {
    refresh(frm) {
        frm.add_custom_button(__("1. Check the file"), () => {
            if (frm.is_dirty()) return frappe.msgprint(__("Save first."));
            frappe.call({method: HIST + "check", freeze: true, freeze_message: __("Checking every row...")}).then(r => {
                const m = r.message || {};
                frappe.msgprint({title: m.errors ? __("{0} rows to fix", [m.errors]) : __("Ready to import"),
                    indicator: m.errors ? "orange" : "green",
                    message: `<pre style="white-space:pre-wrap">${frappe.utils.escape_html(m.text || "")}</pre>`});
                frm.reload_doc();
            });
        });
        frm.add_custom_button(__("2. Import"), () => {
            if (frm.is_dirty()) return frappe.msgprint(__("Save first."));
            frappe.confirm(frm.doc.submit_entries
                ? __("Make and SUBMIT the journal entries from this workbook? Rows imported before are skipped.")
                : __("Make the journal entries from this workbook as drafts to review? Rows imported before are skipped."),
                () => frappe.call({method: HIST + "run", freeze: true, freeze_message: __("Importing...")}).then(r => {
                    frappe.msgprint({title: __("Import"), message:
                        `<pre style="white-space:pre-wrap">${frappe.utils.escape_html(r.message?.text || "")}</pre>`});
                    frm.reload_doc();
                }));
        }).addClass("btn-primary");
        frm.add_custom_button(__("Open the imported entries"), () => frappe.set_route("List", "Journal Entry",
            {user_remark: ["like", "%[HIST %"]}));
    },
});
