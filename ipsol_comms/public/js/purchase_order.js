// Purchase Order tab "Supplier Conversation": every email with the supplier about
// this order (reply, reply all, forward, new email), like the RFQ supplier tiles.
// "Send PO to Supplier" opens the same reply window with the company's PO issuance
// email and the PO PDF attached; nothing goes out before "Preview and send".
(function () {
    const API = "ipsol_comms.services.po_conversations.";
    const api = (m, args, post) => frappe.call({method: API + m, args: args || {}, type: post ? "POST" : "GET"})
        .then(r => r.message);

    function setTabBadge(frm, unread) {
        const link = $(frm.wrapper).find('[data-fieldname="custom_ipsol_po_conv_tab"]').first();
        const target = link.find("a, button").first().length ? link.find("a, button").first() : link;
        target.find(".ipsol-tab-badge").remove();
        if (unread) $("<span class='ipsol-badge is-hot ipsol-tab-badge'>").text(unread).css("margin-left", "6px").appendTo(target);
    }

    async function sendPO(frm) {
        const c = window.ipsolComms;
        if (frm.doc.docstatus !== 1) {
            frappe.msgprint(__("Submit the Purchase Order first, then send it to the supplier."));
            return;
        }
        let data;
        try { data = await api("issuance_email", {po: frm.doc.name}); }
        catch (e) { return; }
        c.compose(frm, "Purchase Order", null, null, "new", null, {
            subject: data.subject, to: data.to, body: data.body, sender: data.sender,
            attachments: [data.file]});
    }

    async function render(frm) {
        const c = window.ipsolComms;
        if (!c || frm.is_new()) return;
        const root = c.shell(frm, "custom_ipsol_po_threads"); if (!root) return;
        frm.__ipsolPoRender = () => render(frm);
        const po = frm.doc.name;
        root.empty().append($("<p class='ipsol-muted'>").text(__("Loading supplier conversation…")));
        let data;
        try { data = await api("summary", {po}); }
        catch (e) { root.empty().text(__("Couldn't load the supplier conversation.")); return; }
        if (frm.doc.name !== po) return;
        root.empty();
        setTabBadge(frm, data.unread);

        const top = $("<div class='ipsol-top'>").appendTo(root);
        c.workspaceHeading(top, frm, "Supplier Conversation");
        const actions = $("<div class='ipsol-actions'>").appendTo(top);
        if (frm.doc.docstatus === 1)
            c.btn("Send PO to Supplier", () => sendPO(frm), "btn-primary btn-sm").appendTo(actions);
        c.btn("Refresh", () => render(frm), "btn-default btn-sm").appendTo(actions);
        c.btn("Rescan emails", async () => {
            await api("rescan", {po}, true);
            frappe.show_alert({message: __("Searching existing emails for this order…"), indicator: "blue"});
            setTimeout(() => render(frm), 12000);
        }, "btn-default btn-sm").appendTo(actions);
        c.btn("Link an email", () => c.searchAndLink(frm, "Purchase Order"), "btn-default btn-sm").appendTo(actions);
        c.btn("Restore unlinked", () => c.restoreUnlinked(frm, "Purchase Order"), "btn-default btn-sm").appendTo(actions);

        const kpis = $("<div class='ipsol-kpis'>").appendTo(root);
        c.kpi(kpis, data.received || 0, "From supplier");
        c.kpi(kpis, data.sent || 0, "Sent by us");
        c.kpi(kpis, data.unread || 0, "Unread");
        c.kpi(kpis, data.needs_reply || 0, "Need reply");
        c.kpi(kpis, data.waiting_days || 0, "Days waiting");

        const note = [__("{0} · {1}", [data.supplier_name || data.supplier, (data.emails || []).join(", ") || __("no email on the supplier")])];
        note.push(__("Emails link by the email thread, the PO number {0} in the subject or text, or by being sent from here.", [po]));
        if ((data.open_pos_for_supplier || 0) > 1)
            note.push(__("This supplier has {0} open POs, so emails without the PO number wait below for you to link.", [data.open_pos_for_supplier]));
        else note.push(__("Every email with this supplier since the PO date is linked too (only open PO)."));
        if ((data.rfqs || []).length) note.push(__("The earlier RFQ conversation ({0}) is included.", [data.rfqs.join(", ")]));
        $("<p class='ipsol-muted ipsol-rfq-note'>").text(note.join(" ")).appendTo(root);

        if ((data.review || []).length) {
            const review = $("<section class='ipsol-rfq-review'>").appendTo(root);
            $("<div class='ipsol-review-head'>").append($("<strong>").text(
                __("Supplier emails to review ({0})", [data.review.length]) + " · " + __("link to this PO, or mark not related"))).appendTo(review);
            for (const mail of data.review) {
                const line = $("<div class='ipsol-review-line'>").appendTo(review);
                $("<a target='_blank'>").attr("href", frappe.utils.get_form_link("Communication", mail.name))
                    .text([mail.subject || __("(No subject)"), mail.sender, c.userTime(mail.communication_date)].filter(Boolean).join(" · "))
                    .appendTo(line);
                const acts = $("<span class='ipsol-actions'>").appendTo(line);
                const act = (action, reason) => c.call("conversations.manual_link", {doctype: "Purchase Order", name: po,
                    communication: mail.name, action, reason}).then(() => render(frm))
                    .catch(() => frappe.msgprint(__("Couldn't update the email.")));
                c.btn("Link to this PO", () => act("Included", "Reviewed on PO"), "btn-default btn-xs").appendTo(acts);
                c.btn("Not related", () => act("Excluded", "Not related to this PO"), "btn-default btn-xs").appendTo(acts);
            }
        }

        const holder = $("<div>").appendTo(root);
        if (!data.total && !(data.review || []).length)
            $("<p class='ipsol-muted'>").text(frm.doc.docstatus === 1
                ? __("No emails yet. Use 'Send PO to Supplier' or 'New email to supplier'.")
                : __("No emails yet. Submit the PO to send it; you can already email the supplier from here.")).appendTo(root);
        try {
            await c.splitView(frm, null, holder, (delta) => setTabBadge(frm, Math.max(0, (data.unread || 0) + delta)),
                {scope: "Purchase Order"});
        } catch (e) { holder.text(__("Couldn't open the supplier emails.")); }
    }

    frappe.ui.form.on("Purchase Order", {
        refresh(frm) {
            if (frm.is_new()) return;
            if (frm.doc.docstatus === 1)
                frm.add_custom_button(__("Send PO to Supplier"), () => sendPO(frm), __("Create"));
            if (!frm.is_dirty()) render(frm);
        },
    });
})();
