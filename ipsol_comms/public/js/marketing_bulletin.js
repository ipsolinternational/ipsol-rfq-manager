const BUL_API = "ipsol_comms.services.marketing.";

frappe.ui.form.on("Marketing Bulletin", {
    refresh(frm) {
        if (frm.is_new()) return;
        preview(frm);
        frm.add_custom_button(__("Send me a Test"), () => {
            const go = () => frappe.call({method: BUL_API + "send_test", args: {bulletin: frm.doc.name}, freeze: true})
                .then(r => frappe.show_alert({message: __("Test sent to {0}", [r.message]), indicator: "green"}, 7));
            frm.is_dirty() ? frm.save().then(go) : go();
        });
        if (frm.doc.status === "Draft") {
            frm.add_custom_button(__("Send to Customers"), () => {
                const go = () => frappe.call({method: BUL_API + "count_audience", args: {bulletin: frm.doc.name}}).then(r => {
                    frappe.confirm(__("Send this bulletin to {0} contacts ({1})? It goes out a few at a time during office hours.",
                        [r.message, frm.doc.audience]), () =>
                        frappe.call({method: BUL_API + "start_sending", args: {bulletin: frm.doc.name}, freeze: true}).then(n => {
                            frappe.show_alert({message: __("{0} recipients queued", [n.message]), indicator: "green"}, 7);
                            frm.reload_doc();
                        }));
                });
                frm.is_dirty() ? frm.save().then(go) : go();
            }).addClass("btn-primary");
        } else {
            frm.set_intro(__("{0}: {1} of {2} sent.", [frm.doc.status, frm.doc.sent_count || 0, frm.doc.recipient_count || 0]),
                frm.doc.status === "Sent" ? "green" : "blue");
        }
    },
});

function preview(frm) {
    frappe.call({method: BUL_API + "preview_bulletin", args: {bulletin: frm.doc.name}}).then(r =>
        frm.get_field("preview_html").$wrapper.html(
            `<div style="border:1px solid var(--border-color);border-radius:6px;padding:8px;background:#fff">${r.message || ""}</div>`));
}
