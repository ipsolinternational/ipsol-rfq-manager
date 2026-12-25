/* IPSOL — Opportunity tabs "Logistics & Documents" and "Accounts & Profit".
 * Logistics: shipments of the case, freight forwarder quotes and hiring, shipping documents checklist.
 * Accounts: booked income / cost / profit from the ledger (case-tagged), planned vs actual, and
 * "Add a cost" which posts an Expense Entry into the company accounts with the case number.
 * Each tab loads only when opened. */
(function () {
    "use strict";
    const $ = window.jQuery;
    const esc = (x) => frappe.utils.escape_html(String(x == null ? "" : x));
    const fmt = (v, cur) => (v || v === 0) ? format_currency(v, cur) : "—";
    const date = (v) => v ? frappe.datetime.str_to_user(String(v).slice(0, 10)) : "—";
    const link = (dt, name, text) => `<a href="${frappe.utils.get_form_link(dt, name)}">${esc(text || name)}</a>`;
    const btn = (label, click, cls = "btn-default btn-xs") => $("<button type='button'>").addClass("btn " + cls)
        .text(__(label)).css("margin", "0 4px 4px 0").on("click", (e) => { e.preventDefault(); e.stopPropagation(); click(); });
    const L = "ipsol_comms.services.case_logistics.", A = "ipsol_comms.services.case_accounts.";
    const DOC_STATES = ["Pending", "Received", "Sent to Customer", "Not Required"];

    function css() {
        if (document.getElementById("ipsol-lg-css")) return;
        $("<style id='ipsol-lg-css'>").text(`
.ipsol-lg table{width:100%;border-collapse:collapse;font-size:12px;margin-bottom:6px}
.ipsol-lg th,.ipsol-lg td{border:1px solid var(--border-color,#e2e6ed);padding:5px 7px;vertical-align:top}
.ipsol-lg th{background:var(--subtle-fg,#f4f6f9);font-weight:600;white-space:nowrap}
.ipsol-lg .num{text-align:right;white-space:nowrap}
.ipsol-lg .card{border:1px solid var(--border-color,#e2e6ed);border-radius:8px;padding:8px 12px;margin:12px 0}
.ipsol-lg .card h4{margin:4px 0}
.ipsol-lg h5{margin:14px 0 6px;font-weight:600}
.ipsol-lg .sub{color:var(--text-muted,#6b7585);font-size:11px}
.ipsol-lg .st{font-size:11px;border-radius:9px;padding:1px 7px;white-space:nowrap;background:#eef1f5}
.ipsol-lg .st.ok{background:#dff3e4;color:#1d6b35}.ipsol-lg .st.warn{background:#fff1d6;color:#8a5a00}.ipsol-lg .st.bad{background:#fbe3e3;color:#a12a2a}
.ipsol-lg .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:4px 14px;font-size:12px;margin:6px 0}
.ipsol-lg .empty{color:var(--text-muted,#6b7585);font-size:12px;margin:4px 0 8px}
.ipsol-lg .warnbox{background:#fff6e0;border:1px solid #f0d48a;border-radius:6px;padding:6px 10px;margin:8px 0;font-size:12px}
.ipsol-lg .profit{font-size:18px;font-weight:700}`).appendTo(document.head);
    }
    const table = (holder, heads) => {
        const t = $("<table>").appendTo($("<div style='overflow-x:auto'>").appendTo(holder));
        $("<tr>").html(heads.map(h => `<th>${esc(__(h))}</th>`).join("")).appendTo(t);
        return t;
    };
    const shell = (frm, field, title, sub, reload) => {
        const f = frm.fields_dict[field];
        const root = (f.$wrapper || $(f.wrapper)).addClass("ipsol-comms ipsol-lg").empty();
        root.closest(".section-body").addClass("ipsol-full-width");
        const top = $("<div class='ipsol-top'>").appendTo(root);
        $("<div class='ipsol-workspace-id'>").append($("<small>").text(sub || "")).append($("<h4>").text(__(title)))
            .append($("<span>").text(frm.doc.name)).appendTo(top);
        btn("Refresh", reload, "btn-default btn-sm").appendTo($("<div class='ipsol-actions'>").appendTo(top));
        return root;
    };

    // ------------------------------------------------------------------ Logistics
    async function renderLogistics(frm) {
        if (!frm.fields_dict.custom_logistics_view || frm.is_new()) return;
        css();
        const opp = frm.doc.name;
        let root = shell(frm, "custom_logistics_view", "Logistics & Documents", "", () => renderLogistics(frm));
        $("<p class='ipsol-muted'>").text(__("Loading shipments…")).appendTo(root);
        let d;
        try { d = (await frappe.call({method: L + "case_logistics", args: {opportunity: opp}})).message; }
        catch (e) { root.find(".ipsol-muted").text(__("Couldn't load the shipments for this inquiry.")); return; }
        if (frm.doc.name !== opp) return;
        root = shell(frm, "custom_logistics_view", "Logistics & Documents", d.cases.join(" · "), () => renderLogistics(frm));

        const k = $("<div class='ipsol-kpis'>").appendTo(root);
        const kpi = (v, l) => $("<div class='ipsol-kpi'>").append($("<strong>").text(v)).append($("<div class='ipsol-muted'>").text(__(l))).appendTo(k);
        kpi(d.shipments.length, "Shipments");
        kpi(d.shipments.filter(s => ["Shipped", "Arrived", "Delivered"].includes(s.status)).length, "Shipped");
        const docsTotal = d.shipments.reduce((a, s) => a + s.documents.length, 0);
        kpi(`${d.shipments.reduce((a, s) => a + s.docs_done, 0)} / ${docsTotal}`, "Documents done");
        kpi(d.shipments.filter(s => s.forwarder_supplier).length, "Forwarders hired");

        estimateCard(root, d, frm);

        // new shipment per sales order
        if (d.sales_orders.length) {
            const bar = $("<div style='margin:8px 0'>").appendTo(root);
            $("<span class='sub'>").text(__("New shipment for: ")).appendTo(bar);
            for (const so of d.sales_orders)
                btn(`${so.name} (${Math.round(so.per_delivered || 0)}% delivered)`, () => frappe.call({
                    method: "ipsol_comms.services.shipping.make_shipment_file", args: {sales_order: so.name}, freeze: true})
                    .then(r => r.message && frappe.set_route("Form", "Shipment File", r.message.name || r.message)), "btn-default btn-xs").appendTo(bar);
        } else {
            $("<div class='empty'>").text(__("Shipments start from a submitted Sales Order (Orders & Payments tab). One Shipment File per shipment; partial shipments get Part 1, 2, 3…")).appendTo(root);
        }

        for (const s of d.shipments) shipmentCard(root, s, d, frm);
    }

    function shipmentCard(root, s, d, frm) {
        const card = $("<div class='card'>").appendTo(root);
        const cls = ["Delivered", "Arrived"].includes(s.status) ? "ok" : s.status === "Shipped" ? "warn" : "";
        $("<h4>").html(`${link("Shipment File", s.name)} <span class="st ${cls}">${esc(__(s.status || "Planned"))}</span> <span class="sub">${esc(s.mode || "")}${s.shipment_part ? " · " + __("Part {0}", [s.shipment_part]) : ""} · ${esc(s.sales_order || "")}</span>`).appendTo(card);
        $("<div class='grid'>").html([
            [__("Route"), `${esc(s.pol || "?")} → ${esc(s.pod || "?")}${s.place_of_delivery && s.place_of_delivery !== s.pod ? " → " + esc(s.place_of_delivery) : ""}`],
            [__("Incoterm"), esc([s.incoterm, s.named_place].filter(Boolean).join(" ") || "—")],
            [__("ETD / ETA"), `${date(s.etd)} / ${date(s.eta)}`],
            [__("Vessel / flight"), esc(s.vessel || "—")],
            [__("BL / AWB"), esc(s.bl || "—")],
            [__("Packages"), `${s.packages || 0} · ${s.gross || 0} kg · ${s.cbm || 0} m³`],
            [__("Forwarder"), s.forwarder_supplier ? `${link("Supplier", s.forwarder_supplier)}${s.freight_cost ? " · " + esc(fmt(s.freight_cost, s.freight_currency)) : ""}` : `<span class="st warn">${__("not hired")}</span>`],
        ].map(([a, b]) => `<div><span class="sub">${a}</span><br>${b}</div>`).join("")).appendTo(card);
        const acts = $("<div>").appendTo(card);
        btn("Open shipment", () => frappe.set_route("Form", "Shipment File", s.name)).appendTo(acts);
        btn("Commercial Invoice", () => frappe.call({method: "ipsol_comms.services.shipping.make_commercial_invoice",
            args: {shipment_file: s.name}, freeze: true}).then(r => r.message && frappe.set_route("Form", "Sales Invoice", r.message.name || r.message))).appendTo(acts);
        btn("CIPL set PDF (sign & stamp)", () => frappe.call({method: "ipsol_comms.services.shipping.cipl_pdf",
            args: {shipment_file: s.name}, freeze: true}).then(r => r.message && window.open(r.message.file_url)), "btn-primary btn-xs").appendTo(acts);

        // freight
        $("<h5>").text(__("Freight forwarder")).appendTo(card);
        if (!s.freight_rfq) {
            $("<div class='empty'>").text(__("No freight quotes requested yet. Fill the packages on the Shipment File first, then request quotes; the forwarders get the route, weights and dimensions only, no customer names.")).appendTo(card);
            btn("Request freight quotes…", () => freightDialog(s, d, frm), "btn-primary btn-xs").appendTo(card);
        } else {
            const f = s.freight;
            $("<div class='sub'>").html(`${link("Request for Quotation", f.rfq)} · ${__("{0} forwarders invited", [f.invited])} · ` +
                Object.entries(f.status).map(([k, v]) => `${esc(__(k))}: ${v}`).join(" · ")).appendTo(card);
            if (!f.offers.length) $("<div class='empty'>").text(__("No freight offer yet. Replies arrive in the RFQ Supplier Conversation tab; mark 'Quotation received' and create the Supplier Quotation to compare here.")).appendTo(card);
            else {
                const t = table(card, ["Forwarder", "Offer", "Total", "Valid till", "Terms", ""]);
                f.offers.forEach((o, i) => {
                    const tr = $("<tr>").appendTo(t);
                    $("<td>").html(`${esc(o.supplier)}${i === 0 ? ` <span class="st ok">${__("lowest")}</span>` : ""}`).appendTo(tr);
                    $("<td>").html(link("Supplier Quotation", o.name)).appendTo(tr);
                    $("<td class='num'>").text(fmt(o.total, o.currency)).appendTo(tr);
                    $("<td>").text(date(o.valid_till)).appendTo(tr);
                    $("<td class='sub'>").text(o.terms).appendTo(tr);
                    const a = $("<td>").appendTo(tr);
                    if (s.freight_supplier_quotation === o.name) $("<span class='st ok'>").text(__("hired")).appendTo(a);
                    else btn("Hire this forwarder", () => frappe.confirm(__("Hire {0} for {1} at {2}?", [o.supplier, s.name, fmt(o.total, o.currency)]),
                        () => frappe.call({method: L + "hire_forwarder", args: {shipment_file: s.name, supplier_quotation: o.name}, freeze: true})
                            .then(() => { frappe.show_alert({message: __("Forwarder hired"), indicator: "green"}); renderLogistics(frm); })), "btn-primary btn-xs").appendTo(a);
                });
            }
        }

        // documents
        $("<h5>").text(__("Shipping documents")).appendTo(card);
        if (!s.documents.length) {
            btn("Add standard checklist", () => frappe.call({method: L + "ensure_documents", args: {shipment_file: s.name}})
                .then(() => renderLogistics(frm)), "btn-default btn-xs").appendTo(card);
            return;
        }
        const t = table(card, ["Document", "Status", "File", "Date", "Sent via (courier & CN)", "Remarks"]);
        for (const doc of s.documents) {
            const tr = $("<tr>").appendTo(t);
            $("<td>").text(__(doc.document)).appendTo(tr);
            const sel = $("<select class='form-control input-xs' style='height:24px;padding:0 4px'>")
                .html(DOC_STATES.map(x => `<option ${x === doc.status ? "selected" : ""} value="${esc(x)}">${esc(__(x))}</option>`).join(""))
                .on("change", () => frappe.call({method: L + "set_document", args: {shipment_file: s.name, row: doc.name, status: sel.val()}})
                    .then(() => frappe.show_alert({message: __("{0}: {1}", [doc.document, sel.val()]), indicator: "green"})));
            $("<td>").append(sel).appendTo(tr);
            const fc = $("<td>").appendTo(tr);
            if (doc.file) $("<a target='_blank'>").attr("href", doc.file).text(__("open")).css("margin-right", "6px").appendTo(fc);
            btn(doc.file ? "Replace" : "Attach", () => new frappe.ui.FileUploader({doctype: "Shipment File", docname: s.name, folder: "Home/Attachments",
                on_success: (file) => frappe.call({method: L + "set_document", args: {shipment_file: s.name, row: doc.name,
                    status: doc.status === "Pending" ? "Received" : doc.status, file: file.file_url}}).then(() => renderLogistics(frm))})).appendTo(fc);
            $("<td>").text(date(doc.doc_date)).appendTo(tr);
            const via = $("<input class='form-control input-xs' style='height:24px;padding:0 4px' placeholder='DHL / TCS + CN no.'>").val(doc.sent_via || "")
                .on("change", () => frappe.call({method: L + "set_document", args: {shipment_file: s.name, row: doc.name, sent_via: via.val()}})
                    .then(() => frappe.show_alert({message: __("Saved"), indicator: "green"})));
            $("<td>").append(via).appendTo(tr);
            $("<td class='sub'>").text(doc.remarks || "").appendTo(tr);
        }
    }

    // quotation stage: estimated packing list + freight enquiry to forwarders, before any order exists
    function estimateCard(root, d, frm) {
        const card = $("<div class='card'>").appendTo(root);
        $("<h4>").text(__("Freight estimate for the quotation")).appendTo(card);
        $("<div class='sub'>").text(__("Before the order: the packing list is estimated from the quotation items (typical valve weights, export plywood cases) and sent to forwarders with the route only — no customer, project or tag references.")).appendTo(card);
        const est = d.estimates || [];
        for (const f of est) {
            $("<div style='margin-top:6px'>").html(`${link("Request for Quotation", f.rfq)} · ${esc(f.title || "")} · ${__("sent {0}, quotes by {1}", [date(f.date), date(f.deadline)])} · ${__("{0} forwarders", [f.invited])} · ` +
                Object.entries(f.status).map(([k, v]) => `${esc(__(k))}: ${v}`).join(" · ")).appendTo(card);
            if (!f.offers.length) { $("<div class='empty'>").text(__("No freight offer yet. Mark replies 'Quotation received' in the RFQ conversation and create the Supplier Quotation to compare here.")).appendTo(card); continue; }
            const t = table(card, ["Forwarder", "Offer", "Total", "Valid till", "Terms"]);
            f.offers.forEach((o, i) => $("<tr>").html(`<td>${esc(o.supplier)}${i === 0 ? ` <span class="st ok">${__("lowest")}</span>` : ""}</td><td>${link("Supplier Quotation", o.name)}</td><td class="num">${esc(fmt(o.total, o.currency))}</td><td>${date(o.valid_till)}</td><td class="sub">${esc(o.terms)}</td>`).appendTo(t));
        }
        const acts = $("<div style='margin-top:6px'>").appendTo(card);
        btn(est.length ? "New freight estimate…" : "Estimate packing & request freight quotes…", () => estimateDialog(d, frm), "btn-primary btn-xs").appendTo(acts);
    }

    async function estimateDialog(d, frm) {
        if (!d.forwarders.length) { frappe.msgprint(__("No freight forwarders with email in ERPNext yet (supplier group 'Freight Forwarding & Shipping Agents').")); return; }
        const r = await frappe.call({method: L + "estimate_packing_list", args: {opportunity: frm.doc.name}, freeze: true});
        const e = r.message, t = e.totals;
        const rows = e.cases.map(c => `<tr><td>${esc(c.case_no)}</td><td>${esc(c.contents)}</td><td class="num">${c.pieces}</td><td>${c.length_cm} × ${c.width_cm} × ${c.height_cm}</td><td class="num">${c.net_kg}</td><td class="num">${c.gross_kg}</td><td class="num">${c.cbm}</td></tr>`).join("");
        const countries = [...new Set(d.forwarders.map(f => f.country || "—"))].sort();
        const dlg = new frappe.ui.Dialog({title: __("Freight estimate — {0}", [frm.doc.name]), size: "extra-large", fields: [
            {fieldtype: "HTML", options: `<div class="ipsol-lg"><p class="text-muted">${esc(__("Estimated from {0}: {1} pcs in {2} cases, {3} kg gross, {4} m³ (W/M {5}). Estimate ±15%; the forwarders get this as an attached spreadsheet.", [e.source, t.pieces, t.cases, t.gross_kg, t.cbm, t.chargeable_wm]))}</p><table><tr><th>${__("Case")}</th><th>${__("Contents")}</th><th>${__("Pcs")}</th><th>${__("L × W × H cm")}</th><th>${__("Net kg")}</th><th>${__("Gross kg")}</th><th>m³</th></tr>${rows}</table></div>`},
            {fieldtype: "Data", fieldname: "pickup", label: __("Pick-up (supplier city, country)"), reqd: 1, description: __("City only — the supplier's name is not sent")},
            {fieldtype: "Data", fieldname: "pol", label: __("Port of loading"), reqd: 1},
            {fieldtype: "Column Break"},
            {fieldtype: "Data", fieldname: "pod", label: __("Port of discharge"), reqd: 1, default: "Karachi, Pakistan"},
            {fieldtype: "Data", fieldname: "inland", label: __("Optional inland delivery to"), description: __("e.g. Lahore — quoted separately")},
            {fieldtype: "Date", fieldname: "deadline", label: __("Quotes by"), default: frappe.datetime.add_days(frappe.datetime.get_today(), 3)},
            {fieldtype: "Section Break"},
            {fieldtype: "MultiSelectList", fieldname: "countries", label: __("Show forwarders from"), get_data: () => countries.map(c => ({value: c, description: ""}))},
            {fieldtype: "MultiCheck", fieldname: "fw", label: __("Forwarders"), columns: 3,
             options: d.forwarders.map(f => ({label: `${f.name}${f.country ? " (" + f.country + ")" : ""}`, value: f.name}))}],
            primary_action_label: __("Send freight RFQ"),
            primary_action: async (v) => {
                if (!(v.fw || []).length) { frappe.msgprint(__("Choose at least one forwarder.")); return; }
                const res = await frappe.call({method: L + "make_estimate_freight_rfq", freeze: true, args: {opportunity: frm.doc.name,
                    forwarders: JSON.stringify(v.fw), pickup: v.pickup, pol: v.pol, pod: v.pod, inland: v.inland, deadline: v.deadline}});
                dlg.hide();
                frappe.show_alert({message: __("{0} sent to {1} forwarders", [res.message.rfq, res.message.invited]), indicator: "green"});
                renderLogistics(frm);
            }});
        dlg.fields_dict.countries.$input && dlg.fields_dict.countries.$wrapper.on("change", () => {
            const pick = dlg.get_value("countries") || [];
            dlg.fields_dict.fw.$wrapper.find(".checkbox").each(function () {
                const lbl = $(this).text(); $(this).toggle(!pick.length || pick.some(c => lbl.includes("(" + c + ")") || (c === "—" && !/\(/.test(lbl))));
            });
        });
        dlg.show();
    }

    function freightDialog(s, d, frm) {
        if (!d.forwarders.length) { frappe.msgprint(__("No freight forwarders with email in ERPNext yet (supplier group 'Freight Forwarding & Shipping Agents').")); return; }
        const dlg = new frappe.ui.Dialog({title: __("Request freight quotes — {0}", [s.name]), size: "large", fields: [
            {fieldtype: "HTML", options: `<p class="text-muted">${esc(__("Route {0} → {1}, {2} packages, {3} kg, {4} m³. Forwarders receive only these shipment details.", [s.pol || "?", s.pod || "?", s.packages, s.gross, s.cbm]))}</p>`},
            {fieldtype: "MultiCheck", fieldname: "fw", label: __("Forwarders"), columns: 2,
             options: d.forwarders.map(f => ({label: `${f.name}${f.country ? " (" + f.country + ")" : ""}`, value: f.name}))},
            {fieldtype: "Date", fieldname: "deadline", label: __("Quotes by"), default: frappe.datetime.add_days(frappe.datetime.get_today(), 3)}],
            primary_action_label: __("Send RFQ"),
            primary_action: async (v) => {
                const r = await frappe.call({method: L + "make_freight_rfq", freeze: true,
                    args: {shipment_file: s.name, forwarders: JSON.stringify(v.fw || []), deadline: v.deadline}});
                dlg.hide();
                frappe.show_alert({message: __("{0} sent to {1} forwarders", [r.message.rfq, r.message.invited]), indicator: "green"});
                renderLogistics(frm);
            }});
        dlg.show();
    }

    // ------------------------------------------------------------------ Accounts
    async function renderAccounts(frm) {
        if (!frm.fields_dict.custom_accounts_view || frm.is_new()) return;
        css();
        const opp = frm.doc.name;
        let root = shell(frm, "custom_accounts_view", "Accounts & Profit", "", () => renderAccounts(frm));
        $("<p class='ipsol-muted'>").text(__("Loading accounts…")).appendTo(root);
        let d;
        try { d = (await frappe.call({method: A + "case_accounts", args: {opportunity: opp}})).message; }
        catch (e) { root.find(".ipsol-muted").text(__("Couldn't load the accounts for this inquiry.")); return; }
        if (frm.doc.name !== opp) return;
        root = shell(frm, "custom_accounts_view", "Accounts & Profit", d.cases.join(" · "), () => renderAccounts(frm));
        const money = (o) => Object.keys(o || {}).length ? Object.entries(o).map(([c, v]) => format_currency(v, c)).join(" + ") : "—";

        // booked profit per company
        $("<h5>").text(__("Booked in the accounts (invoices, payments and costs tagged with the case number)")).appendTo(root);
        if (!d.booked.length) $("<div class='empty'>").text(__("Nothing booked yet. Sales/purchase invoices and costs added below appear here as soon as they are submitted.")).appendTo(root);
        for (const b of d.booked) {
            const k = $("<div class='ipsol-kpis'>").appendTo(root);
            const kpi = (v, l, color) => $("<div class='ipsol-kpi'>").append($("<strong>").text(v).css("color", color || ""))
                .append($("<div class='ipsol-muted'>").text(l)).appendTo(k);
            // shown in the currency the case was sold in; the books stay in the company currency (AED / PKR)
            const deal = b.deal_ok && b.deal_currency && b.deal_currency !== b.currency;
            const P = deal ? "deal_" : "", cur = deal ? b.deal_currency : b.currency;
            const sub = (field) => deal ? `${__("Books")}: ${fmt(b[field], b.currency)}` : "";
            const kpi2 = (v, l, s, color) => $("<div class='ipsol-kpi'>").append($("<strong>").text(v).css("color", color || ""))
                .append($("<div class='ipsol-muted'>").text(l)).append(s ? $("<div class='ipsol-muted'>").css("font-size", "11px").text(s) : null).appendTo(k);
            kpi2(b.company.split(" ")[0], __("Company"), deal ? __("Deal currency {0} · rate {1}", [b.deal_currency, flt(b.deal_rate, 4)]) : "");
            kpi2(fmt(b[P + "income"], cur), __("Income (sales)"), sub("income"));
            kpi2(fmt(b[P + "cost"], cur), __("All costs"), sub("cost"));
            if (!b[P + "income"]) kpi2("—", __("Profit"), __("shows once the sales invoice is submitted"), "#6b7280");
            else kpi2(fmt(b[P + "profit"], cur), __("Profit"), sub("profit"), b[P + "profit"] < 0 ? "#a12a2a" : "#1d6b35");
            kpi2(b[P + "margin_percent"] == null ? "—" : `${b[P + "margin_percent"]}%`, __("Margin on cost"),
                 b[P + "income"] ? "" : __("no sale invoiced yet"));
        }
        if ((d.draft_invoices || []).length) $("<div class='warnbox'>").html(`<b>${__("Draft, not booked yet")}:</b> ` +
            d.draft_invoices.map(u => `${link(u.doctype, u.name)} (${esc(fmt(u.grand_total, u.currency))})`).join(", ") +
            ` — ${__("submit to book the income / cost in the accounts.")}`).appendTo(root);
        if (d.untagged.length) $("<div class='warnbox'>").html(`<b>${__("Not counted above")}:</b> ` +
            d.untagged.map(u => `${link(u.doctype, u.name)} (${esc(fmt(u.grand_total, u.currency))})`).join(", ") +
            ` — ${__("these submitted invoices have no case number (Trade File). Set it on the invoice so the profit is complete.")}`).appendTo(root);

        // planned vs committed
        $("<h5>").text(__("Planned and committed")).appendTo(root);
        const t = table(root, ["Source", "Document", "Cost", "Selling", "Profit", "Margin"]);
        for (const p of d.planned) $("<tr>").html(`<td>${esc(__(p.type))}</td><td>${link(p.type, p.name)}</td>
            <td class="num">${esc(fmt(p.total_cost || p.landed_cost, p.currency))}</td><td class="num">${esc(fmt(p.selling_total, p.currency))}</td>
            <td class="num">${esc(fmt(p.margin_amount, p.currency))}</td><td class="num">${p.margin_percent != null ? esc(p.margin_percent) + "%" : "—"}</td>`).appendTo(t);
        $("<tr>").html(`<td>${__("Orders")}</td><td>${__("Customer orders / supplier orders")}</td><td class="num">${esc(money(d.purchase_value))}</td>
            <td class="num">${esc(money(d.order_value))}</td><td></td><td></td>`).appendTo(t);

        // add a cost
        $("<h5>").text(__("Add a cost to this case")).appendTo(root);
        const companies = Object.keys(d.case_by_company).filter(Boolean);
        if (!companies.length) $("<div class='empty'>").text(__("This inquiry has no case number yet.")).appendTo(root);
        else btn("+ Add cost (freight, bank, courier, customs, inspection…)", () => costDialog(d, companies, frm), "btn-primary btn-sm").appendTo(root);

        // costs added
        $("<h5>").text(__("Case costs entered")).appendTo(root);
        if (!d.expenses.length) $("<div class='empty'>").text(__("None yet.")).appendTo(root);
        else {
            const t2 = table(root, ["Entry", "Date", "Type", "Amount", "In company currency", "Payee / ref.", "Status"]);
            for (const e of d.expenses) $("<tr>").html(`<td>${link("Expense Entry", e.name)}</td><td>${date(e.posting_date)}</td><td>${esc(__(e.expense_type))}</td>
                <td class="num">${esc(fmt(e.amount, e.account_currency))}</td><td class="num">${esc(format_number(e.base_amount, null, 2))}</td>
                <td class="sub">${esc([e.payee, e.reference_no].filter(Boolean).join(" · "))}</td>
                <td>${e.docstatus === 1 ? `<span class="st ok">${__("Posted")}</span>` : `<span class="st warn">${__("Draft")}</span>`}</td>`).appendTo(t2);
        }

        // cost by account
        if (d.cost_lines.length) {
            $("<h5>").text(__("Costs by account (from the ledger)")).appendTo(root);
            const t3 = table(root, ["Company", "Account", "Amount"]);
            for (const c of d.cost_lines) $("<tr>").html(`<td>${esc(c.company.split(" ")[0])}</td><td>${esc(c.account)}</td><td class="num">${esc(fmt(c.amount, c.currency))}${c.deal_currency && c.deal_currency !== c.currency ? ` <span class="ipsol-muted">(${esc(fmt(c.deal_amount, c.deal_currency))})</span>` : ""}</td>`).appendTo(t3);
        }
    }

    function costDialog(d, companies, frm) {
        const accountsFor = (c) => (d.pay_accounts[c] || []).map(a => ({label: `${a.name} (${a.account_currency})`, value: a.name}));
        const dlg = new frappe.ui.Dialog({title: __("Add a cost to this case"), fields: [
            {fieldtype: "Select", fieldname: "company", label: __("Company"), options: companies, default: companies[0], reqd: 1,
             onchange: () => dlg.set_df_property("paid_from", "options", accountsFor(dlg.get_value("company")))},
            {fieldtype: "Select", fieldname: "expense_type", label: __("Cost type"), options: d.cost_types, reqd: 1},
            {fieldtype: "Currency", fieldname: "amount", label: __("Amount (in the paid-from account's currency)"), reqd: 1},
            {fieldtype: "Select", fieldname: "paid_from", label: __("Paid from (bank / cash)"), options: accountsFor(companies[0]), reqd: 1},
            {fieldtype: "Column Break"},
            {fieldtype: "Date", fieldname: "posting_date", label: __("Date"), default: d.today, reqd: 1},
            {fieldtype: "Data", fieldname: "payee", label: __("Paid to (forwarder, bank, courier…)")},
            {fieldtype: "Data", fieldname: "reference_no", label: __("Invoice / receipt no.")},
            {fieldtype: "Small Text", fieldname: "description", label: __("Description")},
            {fieldtype: "Check", fieldname: "submit", label: __("Post to the accounts now"), default: 1}],
            primary_action_label: __("Save cost"),
            primary_action: async (v) => {
                const r = await frappe.call({method: A + "add_cost", freeze: true, args: {opportunity: frm.doc.name, ...v, submit: v.submit ? 1 : 0}});
                dlg.hide();
                frappe.show_alert({message: __("{0} saved{1}", [r.message.expense_entry, r.message.journal_entry ? " · " + r.message.journal_entry : ""]), indicator: "green"});
                renderAccounts(frm);
            }});
        dlg.show();
    }

    window.ipsolLogistics = {renderLogistics, renderAccounts};
})();

frappe.ui.form.on("Opportunity", {
    refresh(frm) {
        if (frm.is_new()) return;
        const hook = (tabField, viewField, fn, flag) => {
            if (!frm.fields_dict[viewField]) return;
            const tab = (frm.layout && frm.layout.tabs || []).find(t => t.df && t.df.fieldname === tabField);
            const link = tab && tab.tab_link && tab.tab_link.length ? tab.tab_link : $(frm.wrapper).find(`[data-fieldname="${tabField}"]`).first();
            frm[flag] = null;
            const show = () => { if (frm[flag] === frm.doc.name) return; frm[flag] = frm.doc.name; fn(frm); };
            if (link && link.length) {
                link.off("click." + flag).on("click." + flag, show);
                link.find("a, button").off("shown.bs.tab." + flag).on("shown.bs.tab." + flag, show);
            }
            if (tab && typeof tab.is_active === "function" && tab.is_active()) show();
        };
        hook("custom_logistics_tab", "custom_logistics_view", window.ipsolLogistics.renderLogistics, "__ipsolLgLoaded");
        hook("custom_accounts_tab", "custom_accounts_view", window.ipsolLogistics.renderAccounts, "__ipsolAcLoaded");
    }
});
