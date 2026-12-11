const SUPIMP = "ipsol_comms.services.supplier_import.";
frappe.ui.form.on("IPSOL Supplier Import", {
    refresh(frm) {
        frm.add_custom_button(__("1. Check the file"), () => {
            if (frm.is_dirty()) return frappe.msgprint(__("Save first."));
            frappe.call({method: SUPIMP + "check", freeze: true, freeze_message: __("Reading the file...")}).then(r => {
                const m = r.message || {};
                frappe.msgprint({title: m.errors ? __("Fix these first") : __("Ready to import"),
                    indicator: m.errors ? "orange" : "green",
                    message: `<pre style="white-space:pre-wrap">${frappe.utils.escape_html(m.text || "")}</pre>`});
                frm.reload_doc();
            });
        });
        frm.add_custom_button(__("2. Start Import"), () => {
            if (frm.is_dirty()) return frappe.msgprint(__("Save first."));
            frappe.confirm(__("Create the suppliers from this file in the background? Existing suppliers are skipped."),
                () => frappe.call({method: SUPIMP + "start"}).then(() => {
                    frappe.show_alert({message: __("Import started. Refresh this page to see progress."), indicator: "green"}, 8);
                    frm.reload_doc();
                }));
        }).addClass("btn-primary");
        frm.add_custom_button(__("Refresh progress"), () => frm.reload_doc());
    },
});
