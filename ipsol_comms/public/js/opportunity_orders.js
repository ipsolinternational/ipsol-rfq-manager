/* IPSOL — Opportunity tab "Orders & Payments".
 * Customer side (quotations, customer PO / Sales Order, LC / CAD / advance, invoices) and
 * supplier side (Purchase Orders, supplier invoices), with one payment timeline for both.
 * Loads only when the tab is opened; every button opens or creates the real ERPNext document. */
(function () {
    "use strict";
    const $ = window.jQuery;
    const esc = (x) => frappe.utils.escape_html(String(x == null ? "" : x));
    const fmt = (v, cur) => (v || v === 0) ? format_currency(v, cur) : "—";
    const date = (v) => v ? frappe.datetime.str_to_user(String(v).slice(0, 10)) : "—";
    const link = (dt, name, text) => `<a href="${frappe.utils.get_form_link(dt, name)}">${esc(text || name)}</a>`;
    const pct = (v) => `${Math.round(v || 0)}%`;
    const btn = (label, click, cls = "btn-default btn-xs") => $("<button type='button'>").addClass("btn " + cls)
        .text(__(label)).css("margin", "0 4px 4px 0").on("click", (e) => { e.preventDefault(); e.stopPropagation(); click(); });
    const STATE = {overdue: ["Overdue", "bad"], due_soon: ["Due within 7 days", "warn"], upcoming: ["Upcoming", ""],
                   paid: ["Paid", "ok"], no_date: ["No due date", "warn"]};
    const money = (obj) => Object.keys(obj || {}).length ? Object.entries(obj).map(([c, v]) => format_currency(v, c)).join(" + ") : "—";

    function css() {
        if (document.getElementById("ipsol-ord-css")) return;
        $("<style id='ipsol-ord-css'>").text(`
.ipsol-ord table{width:100%;border-collapse:collapse;font-size:12px;margin-bottom:6px}
.ipsol-ord th,.ipsol-ord td{border:1px solid var(--border-color,#e2e6ed);padding:5px 7px;vertical-align:top}
.ipsol-ord th{background:var(--subtle-fg,#f4f6f9);font-weight:600;white-space:nowrap}
.ipsol-ord .num{text-align:right;white-space:nowrap}
.ipsol-ord .scroll{overflow-x:auto}
.ipsol-ord h5{margin:16px 0 6px;font-weight:600}
.ipsol-ord .side{border:1px solid var(--border-color,#e2e6ed);border-radius:8px;padding:4px 12px 10px;margin:12px 0}
.ipsol-ord .side>h4{margin:8px 0 2px}
.ipsol-ord .sub{color:var(--text-muted,#6b7585);font-size:11px}
.ipsol-ord .st{font-size:11px;border-radius:9px;padding:1px 7px;white-space:nowrap;background:#eef1f5}
.ipsol-ord .st.ok{background:#dff3e4;color:#1d6b35}.ipsol-ord .st.warn{background:#fff1d6;color:#8a5a00}.ipsol-ord .st.bad{background:#fbe3e3;color:#a12a2a}
.ipsol-ord .empty{color:var(--text-muted,#6b7585);font-size:12px;margin:4px 0 8px}`).appendTo(document.head);
    }

    function table(holder, heads) {
        const t = $("<table>").appendTo($("<div class='scroll'>").appendTo(holder));
        $("<tr>").html(heads.map(h => `<th>${esc(__(h))}</th>`).join("")).appendTo(t);
        return t;
    }

    function paymentEntry(dt, dn) {
        frappe.call({method: "erpnext.accounts.doctype.payment_entry.payment_entry.get_payment_entry", args: {dt, dn}, freeze: true})
            .then(r => { const doc = frappe.model.sync(r.message); frappe.set_route("Form", doc[0].doctype, doc[0].name); });
    }
    const mapped = (method, source_name) => frappe.model.open_mapped_doc({method, source_name});

    async function render(frm) {
        const field = frm.fields_dict.custom_orders_view;
        if (!field || frm.is_new()) return;
        css();
        const root = (field.$wrapper || $(field.wrapper)).addClass("ipsol-comms ipsol-ord");
        root.closest(".section-body").addClass("ipsol-full-width");
        const opp = frm.doc.name;
        root.empty().append($("<p class='ipsol-muted'>").text(__("Loading orders and payments…")));
        let d;
        try { d = (await frappe.call({method: "ipsol_comms.services.case_orders.case_orders", args: {opportunity: opp}})).message; }
        catch (e) { root.empty().text(__("Couldn't load the orders for this inquiry.")); return; }
        if (frm.doc.name !== opp) return;
        root.empty();

        const top = $("<div class='ipsol-top'>").appendTo(root);
        $("<div class='ipsol-workspace-id'>").append($("<small>").text(d.cases.join(" · ") || __("No case number yet")))
            .append($("<h4>").text(__("Orders & Payments")))
            .append($("<span>").text(d.opportunities.length > 1 ? __("Includes linked inquiry {0}", [d.opportunities[1]]) : opp)).appendTo(top);
        btn("Refresh", () => render(frm), "btn-default btn-sm").appendTo($("<div class='ipsol-actions'>").appendTo(top));

        const k = $("<div class='ipsol-kpis'>").appendTo(root);
        const kpi = (v, l) => $("<div class='ipsol-kpi'>").append($("<strong>").text(v)).append($("<div class='ipsol-muted'>").text(__(l))).appendTo(k);
        const sum = (rows) => rows.filter(r => r.docstatus === 1).reduce((a, r) => { a[r.currency] = (a[r.currency] || 0) + r.grand_total; return a; }, {});
        kpi(money(sum(d.sales_orders)), "Customer orders");
        kpi(money(sum(d.purchase_orders)), "Supplier orders");
        kpi(money(d.totals.received), "Received from customer");
        kpi(money(d.totals.receivable), "Still to receive");
        kpi(money(d.totals.paid), "Paid to suppliers");
        kpi(money(d.totals.payable), "Still to pay");
        const overdue = d.schedule.filter(r => r.state === "overdue").length;
        if (overdue) kpi(overdue, "Overdue payments").find("strong").css("color", "#a12a2a");

        // ---------------- customer side
        const cust = $("<div class='side'>").appendTo(root);
        $("<h4>").text(__("Customer side")).appendTo(cust);

        $("<h5>").text(__("Quotations")).appendTo(cust);
        if (!d.quotations.length) $("<div class='empty'>").text(__("No quotation yet — make one from the Comparison & Costing tab.")).appendTo(cust);
        else {
            const t = table(cust, ["Quotation", "Company", "Date", "Valid till", "Total", "Payment terms", "Status", ""]);
            for (const q of d.quotations) {
                const tr = $("<tr>").appendTo(t);
                const expired = q.valid_till && q.docstatus === 1 && q.status !== "Ordered" && q.valid_till < frappe.datetime.get_today();
                $("<td>").html(link("Quotation", q.name)).appendTo(tr);
                $("<td>").text(q.company).appendTo(tr);
                $("<td>").text(date(q.transaction_date)).appendTo(tr);
                $("<td>").html(`${date(q.valid_till)}${expired ? ` <span class="st bad">${__("expired")}</span>` : ""}`).appendTo(tr);
                $("<td class='num'>").text(fmt(q.grand_total, q.currency)).appendTo(tr);
                $("<td class='sub'>").text(q.custom_payment_terms_text || "—").appendTo(tr);
                $("<td>").text(__(q.docstatus === 0 ? "Draft" : q.status)).appendTo(tr);
                const a = $("<td>").appendTo(tr);
                if (q.docstatus === 1 && !["Ordered", "Lost", "Cancelled", "Expired"].includes(q.status))
                    btn("Customer PO received → Sales Order", () => mapped("erpnext.selling.doctype.quotation.quotation.make_sales_order", q.name), "btn-primary btn-xs").appendTo(a);
            }
        }

        $("<h5>").text(__("Customer PO / Sales Orders")).appendTo(cust);
        if (!d.sales_orders.length) $("<div class='empty'>").text(__("No order yet. When the customer's PO arrives, click 'Customer PO received → Sales Order' on the quotation.")).appendTo(cust);
        else {
            const t = table(cust, ["Sales Order", "Customer PO", "PI no.", "Total", "Payment", "Delivered", "Billed", "Advance received", "Status", ""]);
            for (const s of d.sales_orders) {
                const tr = $("<tr>").appendTo(t);
                $("<td>").html(`${link("Sales Order", s.name)}<div class="sub">${esc(s.company)}<br>${esc(s.customer_name || s.customer)}</div>`).appendTo(tr);
                $("<td>").html(`${esc(s.po_no || "—")}<div class="sub">${date(s.po_date)}</div>${s.custom_customer_po_file ? `<a class="sub" href="${esc(s.custom_customer_po_file)}" target="_blank">${__("PO file")}</a>` : ""}`).appendTo(tr);
                $("<td>").text(s.custom_pi_no || "—").appendTo(tr);
                $("<td class='num'>").text(fmt(s.grand_total, s.currency)).appendTo(tr);
                $("<td class='sub'>").html(`${esc(s.custom_payment_method || "")}${s.custom_payment_terms_text ? "<br>" + esc(s.custom_payment_terms_text) : ""}` || "—").appendTo(tr);
                $("<td class='num'>").text(pct(s.per_delivered)).appendTo(tr);
                $("<td class='num'>").text(pct(s.per_billed)).appendTo(tr);
                $("<td class='num'>").text(fmt(s.advance_paid, s.currency)).appendTo(tr);
                $("<td>").text(__(s.docstatus === 0 ? "Draft" : s.status)).appendTo(tr);
                const a = $("<td>").appendTo(tr);
                if (s.docstatus === 0) { btn("Open to complete & submit", () => frappe.set_route("Form", "Sales Order", s.name), "btn-primary btn-xs").appendTo(a); continue; }
                btn("Supplier POs from costing", () => frappe.call({method: "ipsol_comms.services.orders.make_purchase_orders", args: {sales_order: s.name}, freeze: true})
                    .then(r => { frappe.msgprint(__("Draft Purchase Orders: {0}", [(r.message || []).join(", ")])); render(frm); })).appendTo(a);
                btn("Proforma Invoice PDF", () => frappe.call({method: "ipsol_comms.services.orders.proforma_pdf", args: {sales_order: s.name}, freeze: true})
                    .then(r => r.message && frappe.db.get_value("File", r.message.name, "file_url"))
                    .then(x => x && x.message && x.message.file_url && window.open(x.message.file_url))).appendTo(a);
                if (s.custom_payment_method) btn("LC / CAD / Advance", () => frappe.call({method: "ipsol_comms.services.payment_docs.make_payment_document", args: {sales_order: s.name}})
                    .then(r => { const m = r.message || {}; if (m.name) frappe.set_route("Form", m.doctype, m.name); else frappe.new_doc(m.doctype, {sales_order: s.name}); })).appendTo(a);
                btn("Receive payment", () => paymentEntry("Sales Order", s.name)).appendTo(a);
                if ((s.per_billed || 0) < 100) btn("Make invoice", () => mapped("erpnext.selling.doctype.sales_order.sales_order.make_sales_invoice", s.name)).appendTo(a);
            }
        }

        if (d.payment_docs.length) {
            $("<h5>").text(__("LC / CAD / Advance")).appendTo(cust);
            const t = table(cust, ["Document", "Status", "Amount", "Key dates", "Received / outstanding"]);
            for (const p of d.payment_docs) {
                const tr = $("<tr>").appendTo(t);
                $("<td>").html(`${link(p.doctype, p.name, p.lc_no ? `${p.name} (${p.lc_no})` : p.name)}<div class="sub">${esc(__(p.doctype))} · ${esc(p.sales_order)}</div>`).appendTo(tr);
                $("<td>").text(__(p.status || "")).appendTo(tr);
                $("<td class='num'>").text(fmt(p.lc_amount || p.amount || p.advance_amount, p.currency)).appendTo(tr);
                const dates = p.doctype === "Letter of Credit" ? `${__("Last shipment")} ${date(p.latest_shipment_date)} · ${__("Expiry")} ${date(p.expiry_date)}`
                    : p.doctype === "CAD Collection" ? `${__("Maturity")} ${date(p.maturity_date)}`
                    : `${__("Advance due")} ${date(p.advance_due_date)} · ${__("Balance due")} ${date(p.balance_due_date)}`;
                $("<td class='sub'>").text(dates).appendTo(tr);
                const recv = p.doctype === "CAD Collection" ? fmt(p.amount_received, p.currency)
                    : p.doctype === "Advance Payment" ? `${fmt((p.advance_received || 0) + (p.balance_received || 0), p.currency)} / ${fmt(p.outstanding, p.currency)}` : "—";
                $("<td class='num'>").text(recv).appendTo(tr);
            }
        }

        $("<h5>").text(__("Customer invoices")).appendTo(cust);
        invoices(cust, d.sales_invoices, "Sales Invoice", "customer_name");

        // ---------------- supplier side
        const sup = $("<div class='side'>").appendTo(root);
        $("<h4>").text(__("Supplier side")).appendTo(sup);
        $("<h5>").text(__("Purchase Orders")).appendTo(sup);
        if (!d.purchase_orders.length) $("<div class='empty'>").text(__("No Purchase Order yet. After the Sales Order is submitted, use 'Supplier POs from costing': one draft PO per chosen supplier at its offer price.")).appendTo(sup);
        else {
            const t = table(sup, ["Purchase Order", "Supplier", "Date / needed by", "Total", "Supplier's payment terms", "Received", "Billed", "Advance paid", "Status", ""]);
            for (const p of d.purchase_orders) {
                const tr = $("<tr>").appendTo(t);
                $("<td>").html(`${link("Purchase Order", p.name)}<div class="sub">${esc(p.company)}</div>`).appendTo(tr);
                $("<td>").html(`${esc(p.supplier_name || p.supplier)}${p.supplier_quotation ? `<div class="sub">${link("Supplier Quotation", p.supplier_quotation)}</div>` : ""}`).appendTo(tr);
                $("<td>").html(`${date(p.transaction_date)}<div class="sub">${date(p.schedule_date)}</div>`).appendTo(tr);
                $("<td class='num'>").text(fmt(p.grand_total, p.currency)).appendTo(tr);
                $("<td class='sub'>").text(p.payment_terms_template || (p.offer_terms ? p.offer_terms.slice(0, 140) + (p.offer_terms.length > 140 ? "…" : "") : "—")).attr("title", p.offer_terms || "").appendTo(tr);
                $("<td class='num'>").text(pct(p.per_received)).appendTo(tr);
                $("<td class='num'>").text(pct(p.per_billed)).appendTo(tr);
                $("<td class='num'>").text(fmt(p.advance_paid, p.currency)).appendTo(tr);
                $("<td>").text(__(p.docstatus === 0 ? "Draft" : p.status)).appendTo(tr);
                const a = $("<td>").appendTo(tr);
                if (p.docstatus === 0) { btn("Open to check & submit", () => frappe.set_route("Form", "Purchase Order", p.name), "btn-primary btn-xs").appendTo(a); continue; }
                btn("Pay supplier", () => paymentEntry("Purchase Order", p.name)).appendTo(a);
                if ((p.per_billed || 0) < 100) btn("Supplier invoice", () => mapped("erpnext.buying.doctype.purchase_order.purchase_order.make_purchase_invoice", p.name)).appendTo(a);
            }
        }
        $("<h5>").text(__("Supplier invoices")).appendTo(sup);
        invoices(sup, d.purchase_invoices, "Purchase Invoice", "supplier_name");

        // ---------------- payment timeline
        const tl = $("<div class='side'>").appendTo(root);
        $("<h4>").text(__("Payment timeline — both sides")).appendTo(tl);
        if (!d.schedule.length) $("<div class='empty'>").text(__("Due dates appear once orders are submitted with payment terms (Payment Terms Template / schedule) or invoices are made.")).appendTo(tl);
        else {
            const t = table(tl, ["Due date", "Side", "Document", "Party", "Term", "Amount", "Paid", "Outstanding", "State"]);
            for (const r of d.schedule) {
                const [label, cls] = STATE[r.state] || ["", ""];
                const tr = $("<tr>").appendTo(t);
                $("<td>").text(date(r.due_date)).appendTo(tr);
                $("<td>").text(r.side === "customer" ? __("Receive from customer") : __("Pay supplier")).appendTo(tr);
                $("<td>").html(link(r.doctype, r.name)).appendTo(tr);
                $("<td>").text(r.party || "").appendTo(tr);
                $("<td class='sub'>").text(r.label || "").appendTo(tr);
                $("<td class='num'>").text(fmt(r.amount, r.currency)).appendTo(tr);
                $("<td class='num'>").text(fmt(r.paid, r.currency)).appendTo(tr);
                $("<td class='num'>").text(fmt(r.outstanding, r.currency)).appendTo(tr);
                $("<td>").html(`<span class="st ${cls}">${esc(__(label))}</span>`).appendTo(tr);
            }
        }
    }

    function invoices(holder, rows, dt, partyField) {
        if (!rows.length) { $("<div class='empty'>").text(__("None yet.")).appendTo(holder); return; }
        const t = table(holder, ["Invoice", "Party", "Date", "Due", "Total", "Outstanding", "Status"]);
        for (const i of rows) {
            const tr = $("<tr>").appendTo(t);
            $("<td>").html(`${link(dt, i.name)}${i.bill_no ? `<div class="sub">${esc(__("Supplier inv."))} ${esc(i.bill_no)}</div>` : ""}`).appendTo(tr);
            $("<td>").text(i[partyField] || "").appendTo(tr);
            $("<td>").text(date(i.posting_date)).appendTo(tr);
            $("<td>").text(date(i.due_date)).appendTo(tr);
            $("<td class='num'>").text(fmt(i.grand_total, i.currency)).appendTo(tr);
            $("<td class='num'>").text(fmt(i.outstanding_amount, i.currency)).appendTo(tr);
            $("<td>").text(__(i.docstatus === 0 ? "Draft" : i.status)).appendTo(tr);
        }
    }

    window.ipsolOrders = {render};
})();

frappe.ui.form.on("Opportunity", {
    refresh(frm) {
        if (frm.is_new() || !frm.fields_dict.custom_orders_view) return;
        const tab = (frm.layout && frm.layout.tabs || []).find(t => t.df && t.df.fieldname === "custom_orders_payments");
        const link = tab && tab.tab_link && tab.tab_link.length ? tab.tab_link
            : $(frm.wrapper).find('[data-fieldname="custom_orders_payments"]').first();
        frm.__ipsolOrdLoaded = null;
        const show = () => {
            if (frm.__ipsolOrdLoaded === frm.doc.name) return;
            frm.__ipsolOrdLoaded = frm.doc.name;
            window.ipsolOrders.render(frm);
        };
        if (link && link.length) {
            link.off("click.ipsolord").on("click.ipsolord", show);
            link.find("a, button").off("shown.bs.tab.ipsolord").on("shown.bs.tab.ipsolord", show);
        }
        if (tab && typeof tab.is_active === "function" && tab.is_active()) show();
    }
});
