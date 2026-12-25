frappe.ui.form.on("IPSOL Email Backfill", {
    refresh(frm) {
        if (frm.doc.status === "Paused") {
            frm.add_custom_button(__("Resume backfill"), async () => {
                await frappe.call("ipsol_comms.services.history.resume");
                await frm.reload_doc();
            });
        }
    }
});
