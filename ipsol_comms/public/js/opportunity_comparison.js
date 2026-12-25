/* IPSOL — Opportunity tab "Comparison & Costing".
 * All supplier offers of the case side by side, technical evaluation per offer,
 * supplier choice per item, and the costing sheets / landed cost / quotations made from them.
 * Loads only when the tab is opened. */
(function () {
    "use strict";
    const $ = window.jQuery;
    const esc = (x) => frappe.utils.escape_html(String(x == null ? "" : x));
    const M = "ipsol_comms.services.comparison.";
    const fmt = (v, cur) => (v || v === 0) ? format_currency(v, cur) : "—";
    const num = (v) => (Math.round((v || 0) * 100) / 100).toLocaleString(undefined, {minimumFractionDigits: 2, maximumFractionDigits: 2});
    const date = (v) => v ? frappe.datetime.str_to_user(v) : "—";
    const TECH_CLASS = {"Acceptable": "ok", "Acceptable with Deviation": "warn", "Clarification Needed": "warn", "Not Acceptable": "bad"};
    const btn = (label, click, cls = "btn-default btn-sm") => $("<button type='button'>").addClass("btn " + cls)
        .text(__(label)).on("click", (e) => { e.preventDefault(); e.stopPropagation(); click(); });

    function css() {
        if (document.getElementById("ipsol-cmp-css")) return;
        $("<style id='ipsol-cmp-css'>").text(`
.ipsol-cmp table{width:100%;border-collapse:collapse;font-size:12px}
.ipsol-cmp th,.ipsol-cmp td{border:1px solid var(--border-color,#e2e6ed);padding:5px 7px;vertical-align:top}
.ipsol-cmp th{background:var(--subtle-fg,#f4f6f9);font-weight:600;white-space:nowrap}
.ipsol-cmp .num{text-align:right;white-space:nowrap}
.ipsol-cmp .scroll{overflow-x:auto;margin:8px 0 14px}
.ipsol-cmp h5{margin:18px 0 6px;font-weight:600}
.ipsol-cmp .cell{cursor:pointer}
.ipsol-cmp .cell:hover{outline:2px solid #9bb6e0;outline-offset:-2px}
.ipsol-cmp .low{background:#e7f6ec}
.ipsol-cmp .sel{background:#dbe8ff;font-weight:700}
.ipsol-cmp .sel.low{background:#cdeed8}
.ipsol-cmp .rej{color:#a0a7b2;background:#f7f7f7;text-decoration:line-through}
.ipsol-cmp .tech{font-size:11px;border-radius:9px;padding:1px 7px;white-space:nowrap;background:#eef1f5;cursor:pointer;border:0}
.ipsol-cmp .tech.ok{background:#dff3e4;color:#1d6b35}.ipsol-cmp .tech.warn{background:#fff1d6;color:#8a5a00}.ipsol-cmp .tech.bad{background:#fbe3e3;color:#a12a2a}
.ipsol-cmp .sub{color:var(--text-muted,#6b7585);font-size:11px}
.ipsol-cmp .bar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:6px 0}
.ipsol-cmp .bar input{width:80px;display:inline-block}
.ipsol-cmp .terms{max-width:260px;white-space:normal}

.ipsol-cmp .grp td{background:var(--subtle-fg,#f4f6f9);font-weight:600}
.ipsol-cmp .pend{color:#8a909b;background:#fafafa}
.ipsol-cmp .sticky{position:sticky;left:0;background:var(--card-bg,#fff);z-index:1}`).appendTo(document.head);
    }

    async function render(frm) {
        const field = frm.fields_dict.custom_comparison_view;
        if (!field || frm.is_new()) return;
        css();
        const root = (field.$wrapper || $(field.wrapper)).addClass("ipsol-comms ipsol-cmp");
        root.closest(".section-body").addClass("ipsol-full-width");
        const opp = frm.doc.name;
        root.empty().append($("<p class='ipsol-muted'>").text(__("Loading offers…")));
        let d;
        try { d = (await frappe.call({method: M + "case_comparison", args: {opportunity: opp}})).message; }
        catch (e) { root.empty().text(__("Couldn't load the supplier offers for this inquiry.")); return; }
        if (frm.doc.name !== opp) return;
        root.empty();
        const cur = d.currency;
        const offers = d.offers.slice().sort((a, b) => (b.complete - a.complete) || (a.items_total_q - b.items_total_q));
        const byName = Object.fromEntries(offers.map(o => [o.name, o]));
        const state = frm.__ipsolCmp && frm.__ipsolCmp.opp === opp ? frm.__ipsolCmp : {opp, sel: null};
        frm.__ipsolCmp = state;
        if (!state.sel) {
            state.sel = {};
            const okSel = (s) => s && (d.offers.find(o => o.name === s) || {}).group === "acceptable" ? s : null;
            d.items.forEach(i => { const s = okSel(d.selected[i.item_code]) || d.lowest[i.item_code]; if (s) state.sel[i.item_code] = s; });
        }

        // Heading
        const top = $("<div class='ipsol-top'>").appendTo(root);
        $("<div class='ipsol-workspace-id'>").append($("<small>").text(d.source_company))
            .append($("<h4>").text(__("Comparison & Costing")))
            .append($("<span>").text(d.via_nikeon ? __("Offers and costing of NIKEON inquiry {0}", [d.source]) : d.source))
            .appendTo(top);
        const acts = $("<div class='ipsol-actions'>").appendTo(top);
        btn("Refresh", () => { state.sel = null; render(frm); }).appendTo(acts);
        btn("Standard comparison report", () => frappe.set_route("query-report", "Supplier Quotation Comparison",
            {company: d.source_company})).appendTo(acts);

        const k = $("<div class='ipsol-kpis'>").appendTo(root);
        const kpi = (v, l) => $("<div class='ipsol-kpi'>").append($("<strong>").text(v)).append($("<div class='ipsol-muted'>").text(__(l))).appendTo(k);
        const noOffer = d.items.filter(i => !Object.keys(d.matrix[i.item_code] || {}).length).length;
        const complete = offers.filter(o => o.complete && o.group === "acceptable");
        const groups = {acceptable: offers.filter(o => o.group === "acceptable"), pending: offers.filter(o => o.group === "pending"),
                        rejected: offers.filter(o => o.group === "rejected")};
        kpi(offers.length, "Supplier offers");
        kpi(groups.acceptable.length, "Technically acceptable");
        kpi(groups.pending.length, "Awaiting technical evaluation");
        kpi(groups.rejected.length, "Rejected");
        kpi(`${d.items.length - noOffer} / ${d.items.length}`, "Items with an offer");
        kpi(complete.length, "Complete acceptable offers");
        if (complete.length) kpi(fmt(Math.min(...complete.map(o => o.items_total_q)), cur), "Lowest complete acceptable");
        const selTotalBox = kpi("", "Selected cost");

        if (!offers.length) {
            $("<div class='ipsol-info'>").text(__("No supplier quotation yet. Mark offers as received in the RFQ Supplier Conversation tab and create the Supplier Quotations; they appear here.")).appendTo(root);
            drawCostings(root, d, frm);
            return;
        }

        // 1) Offers summary
        $("<h5>").text(__("Supplier offers")).appendTo(root);
        const t1 = $("<table>").appendTo($("<div class='scroll'>").appendTo(root));
        $("<tr>").html(["Supplier", "Offer", "Items", "Offer total", `Priced items in ${esc(cur)}`, "Lowest on", "Lead", "Basis", "Valid till", "Technical", "Terms"]
            .map(h => `<th>${__(h)}</th>`).join("")).appendTo(t1);
        const GROUP_TITLE = {acceptable: "Technically acceptable — used for costing", pending: "Awaiting technical evaluation — accept or reject to use",
                             rejected: "Technically rejected — not used"};
        for (const g of ["acceptable", "pending", "rejected"]) {
          if (!groups[g].length) continue;
          $("<tr class='grp'>").append($("<td colspan='11'>").text(`${__(GROUP_TITLE[g])} (${groups[g].length})`)).appendTo(t1);
          for (const o of groups[g]) {
            const tr = $("<tr>").toggleClass("rej", g === "rejected").toggleClass("pend", g === "pending").appendTo(t1);
            $("<td>").html(`<b>${esc(o.supplier)}</b><div class="sub">${esc(o.country || "")}</div>`).appendTo(tr);
            $("<td>").html(`<a href="${frappe.utils.get_form_link("Supplier Quotation", o.name)}" target="_blank">${esc(o.name)}</a>`
                + `<div class="sub">${o.docstatus === 1 ? __("Submitted") : __("Draft")}</div>`).appendTo(tr);
            $("<td class='num'>").html(`${o.quoted} / ${d.items.length}${o.complete ? "" : `<div class="sub">${__("partial")}</div>`}`).appendTo(tr);
            $("<td class='num'>").text(fmt(o.grand_total, o.currency)).appendTo(tr);
            $("<td class='num'>").text(fmt(o.items_total_q, cur)).appendTo(tr);
            $("<td class='num'>").text(o.lowest_items ? __("{0} items", [o.lowest_items]) : "—").appendTo(tr);
            $("<td>").text(o.lead ? __("{0} days", [o.lead]) : "—").appendTo(tr);
            $("<td>").text(o.incoterm || "—").appendTo(tr);
            $("<td>").html(`${date(o.valid_till)}${o.expired ? `<div class="sub" style="color:#a12a2a">${__("expired")}</div>` : ""}`).appendTo(tr);
            const td = $("<td>").appendTo(tr);
            $("<button type='button' class='tech'>").addClass(TECH_CLASS[o.tech] || "").text(o.tech ? __(o.tech) : __("Evaluate"))
                .attr("title", o.tech_note || __("Set technical evaluation")).on("click", () => techDialog(frm, d, o)).appendTo(td);
            if (o.tech_note) $("<div class='sub'>").text(o.tech_note).appendTo(td);
            const quick = $("<div style='margin-top:4px;display:flex;gap:4px'>").appendTo(td);
            if (g !== "acceptable") btn("✓ Accept", () => setTech(frm, o, "Acceptable", o.tech_note), "btn-default btn-xs").appendTo(quick);
            if (g !== "rejected") btn("✗ Reject", () => frappe.prompt({fieldtype: "Small Text", fieldname: "why", label: __("Reason (lower than spec, missing certificate, wrong material…)"), reqd: 1},
                v => setTech(frm, o, "Not Acceptable", v.why), __("Reject {0}", [o.supplier]), __("Reject")), "btn-default btn-xs").appendTo(quick);
            $("<td class='terms sub'>").text(o.terms.length > 160 ? o.terms.slice(0, 160) + "…" : o.terms).attr("title", o.terms).appendTo(tr);
          }
        }

        // 2) Item matrix
        $("<h5>").text(__("Item comparison — click a price to choose that supplier for the item (green = lowest acceptable)")).appendTo(root);
        const bar = $("<div class='bar'>").appendTo(root);
        btn("Lowest acceptable per item", () => { d.items.forEach(i => { const s = d.lowest[i.item_code]; if (s) state.sel[i.item_code] = s; else delete state.sel[i.item_code]; }); drawMatrix(); }).appendTo(bar);
        btn("One supplier for all its items…", () => frappe.prompt([{fieldtype: "Select", fieldname: "sq", label: __("Offer"), reqd: 1,
            options: offers.filter(o => o.group === "acceptable").map(o => ({value: o.name, label: `${o.supplier} (${o.name}) · ${o.quoted}/${d.items.length}`}))}],
            v => { Object.keys(d.matrix).forEach(code => { if (d.matrix[code][v.sq]) state.sel[code] = v.sq; }); drawMatrix(); },
            __("Use one supplier"), __("Apply"))).appendTo(bar);
        const showAll = $("<label class='sub' style='margin-left:8px'><input type='checkbox'> " + esc(__("Also show prices of offers not accepted (for reference)")) + "</label>").appendTo(bar);
        showAll.find("input").prop("checked", !!state.showAll).on("change", (e) => { state.showAll = e.target.checked; drawMatrix(); });
        const t2wrap = $("<div class='scroll'>").appendTo(root);

        function drawMatrix() {
            const t2 = $("<table>").appendTo(t2wrap.empty());
            const cols = offers.filter(o => o.group === "acceptable" || state.showAll);
            if (!groups.acceptable.length) $("<div class='ipsol-info'>").text(__("No offer is marked technically acceptable yet. Use ✓ Accept / ✗ Reject above; only accepted offers can be chosen and costed.")).appendTo(t2wrap);
            $("<tr>").html(`<th class="sticky">#</th><th class="sticky" style="left:28px">${__("Item")}</th><th>${__("Qty")}</th>`
                + cols.map(o => `<th class="num" title="${esc(o.name)}">${esc(o.supplier)}<div class="sub">${esc(o.currency)}${o.tech ? " · " + esc(__(o.tech)) : ""}</div></th>`).join("")
                + `<th>${__("Chosen")}</th><th class="num">${__("Chosen cost")}</th>`).appendTo(t2);
            let total = 0;
            const colTotals = {};
            d.items.forEach((it, n) => {
                const tr = $("<tr>").appendTo(t2);
                $("<td class='sticky'>").text(n + 1).appendTo(tr);
                $("<td class='sticky' style='left:28px;min-width:220px'>").html(`<b>${esc(it.item_code)}</b><div class="sub">${esc(it.description)}</div>`).appendTo(tr);
                $("<td class='num'>").text(`${it.qty} ${it.uom || ""}`).appendTo(tr);
                const cells = d.matrix[it.item_code] || {};
                for (const o of cols) {
                    const c = cells[o.name];
                    const td = $("<td class='num'>").appendTo(tr);
                    if (!c) { td.html("<span class='sub'>—</span>"); continue; }
                    colTotals[o.name] = (colTotals[o.name] || 0) + c.rate_q * it.qty;
                    const rejected = o.group !== "acceptable";
                    td.addClass("cell").toggleClass("rej", rejected).toggleClass("low", d.lowest[it.item_code] === o.name)
                        .toggleClass("sel", state.sel[it.item_code] === o.name)
                        .html(`${num(c.rate_q)}${o.currency !== cur ? `<div class="sub">${esc(o.currency)} ${num(c.rate)}</div>` : ""}${c.lead ? `<div class="sub">${Math.round(c.lead / 7)} wk</div>` : ""}`)
                        .attr("title", rejected ? __("Not technically accepted") : __("Choose {0} for this item", [o.supplier]))
                        .on("click", () => {
                            if (rejected) { frappe.show_alert({message: __("{0} is not technically accepted — accept it first to use it", [o.supplier]), indicator: "orange"}); return; }
                            if (state.sel[it.item_code] === o.name) delete state.sel[it.item_code]; else state.sel[it.item_code] = o.name;
                            drawMatrix();
                        });
                }
                const s = state.sel[it.item_code], c = s && cells[s];
                $("<td>").text(c ? byName[s].supplier : __("not chosen")).toggleClass("sub", !c).appendTo(tr);
                const amt = c ? c.rate_q * it.qty : 0;
                total += amt;
                $("<td class='num'>").text(c ? num(amt) : "—").appendTo(tr);
            });
            $("<tr>").html(`<th class="sticky"></th><th class="sticky" style="left:28px">${__("Total of priced items")}</th><th></th>`
                + cols.map(o => `<th class="num">${num(colTotals[o.name] || 0)}</th>`).join("")
                + `<th></th><th class="num">${esc(cur)} ${num(total)}</th>`).appendTo(t2);
            selTotalBox.find("strong").text(fmt(total, cur));
            const missing = d.items.filter(i => !state.sel[i.item_code]).length;
            note.text(missing ? __("{0} item(s) have no chosen supplier; the costing keeps them unpriced.", [missing]) : "");
        }

        // 3) To costing
        const go = $("<div class='bar'>").appendTo(root);
        const latest = d.costings[0];
        const marginIn = $("<input type='number' step='0.5' class='form-control input-sm'>")
            .val(latest ? latest.default_margin_percent : (d.is_ipsol ? 15 : 20));
        if (d.pricing) {
            $("<span>").text(__("Margin % (markup on cost)")).appendTo(go);
            marginIn.appendTo(go);
        }
        const lockedQ = latest && latest.quotation && d.quotations[latest.quotation] && d.quotations[latest.quotation].docstatus < 2;
        const label = !latest ? "Create Costing Sheet" : lockedQ ? "Create new costing revision" : `Update ${latest.name}`;
        btn(label, () => makeCosting(false), "btn-primary btn-sm").appendTo(go);
        if (latest && !lockedQ) btn("Create new revision", () => makeCosting(true)).appendTo(go);
        const note = $("<span class='sub'>").appendTo(go);
        async function makeCosting(newRev) {
            const r = await frappe.call({method: M + "costing_from_selection", freeze: true, freeze_message: __("Building costing…"),
                args: {opportunity: opp, selection: JSON.stringify(state.sel), margin: d.pricing ? marginIn.val() : "", new_revision: newRev ? 1 : 0}});
            const m = r.message || {};
            frappe.show_alert({message: __("{0} {1}", [m.costing_sheet, m.updated ? __("updated") : __("created")]), indicator: "green"});
            render(frm);
        }
        drawMatrix();
        drawCostings(root, d, frm);
    }

    function drawCostings(root, d, frm) {
        const cur = d.currency;
        $("<h5>").text(__("Costing sheets")).appendTo(root);
        if (!d.costings.length) { $("<p class='ipsol-muted'>").text(__("No costing sheet yet.")).appendTo(root); }
        else {
            const t = $("<table>").appendTo($("<div class='scroll'>").appendTo(root));
            const heads = d.pricing ? ["Costing", "Created", "Main supplier", "Margin", "Cost", "Selling", "Profit", "Quotation", ""]
                : ["Costing", "Created", "Main supplier", "Cost"];
            $("<tr>").html(heads.map(h => `<th>${__(h)}</th>`).join("")).appendTo(t);
            for (const c of d.costings) {
                const q = c.quotation && d.quotations[c.quotation];
                const tr = $("<tr>").appendTo(t);
                $("<td>").html(`<a href="${frappe.utils.get_form_link("Costing Sheet", c.name)}">${esc(c.name)}</a>${c.margin_flag ? `<div class="sub" style="color:#a12a2a">${esc(c.margin_flag)}</div>` : ""}`).appendTo(tr);
                $("<td>").text(frappe.datetime.str_to_user(c.creation).slice(0, 10)).appendTo(tr);
                $("<td>").text(c.source_supplier || __("best per item")).appendTo(tr);
                if (!d.pricing) { $("<td class='num'>").text(fmt(c.total_cost, c.currency || cur)).appendTo(tr); continue; }
                $("<td class='num'>").text(`${num(c.margin_percent)} %`).appendTo(tr);
                $("<td class='num'>").text(fmt(c.total_cost, c.currency || cur)).appendTo(tr);
                $("<td class='num'>").text(fmt(c.selling_total, c.currency || cur)).appendTo(tr);
                $("<td class='num'>").text(fmt(c.margin_amount, c.currency || cur)).appendTo(tr);
                $("<td>").html(q ? `<a href="${frappe.utils.get_form_link("Quotation", q.name)}">${esc(q.name)}</a><div class="sub">${esc(__(q.status || (q.docstatus ? "Submitted" : "Draft")))} · ${esc(format_currency(q.grand_total, q.currency))}</div>` : "—").appendTo(tr);
                const a = $("<td>").appendTo(tr);
                if (!q) btn("Make draft quotation", () => frappe.call({method: "ipsol_comms.services.costing.make_quotation", args: {costing_sheet: c.name}, freeze: true})
                    .then(r => r.message && frappe.set_route("Form", "Quotation", r.message)), "btn-default btn-xs").appendTo(a);
                if (!d.is_ipsol && frm.doc.custom_linked_inquiry)
                    btn("Send to IPSOL (landed cost)", () => frappe.call({method: "ipsol_comms.services.landed_cost.from_costing", args: {costing_sheet: c.name}, freeze: true})
                        .then(r => r.message && frappe.set_route("Form", "Landed Cost Sheet", r.message)), "btn-default btn-xs").appendTo(a);
            }
        }
        if (d.pricing && (d.is_ipsol || d.landed.length)) {
            $("<h5>").text(__("IPSOL landed cost (PKR)")).appendTo(root);
            if (!d.landed.length) {
                $("<p class='ipsol-muted'>").text(__("No landed cost sheet yet. In the NIKEON inquiry, use 'Send to IPSOL' on the chosen costing.")).appendTo(root);
            } else {
                const t = $("<table>").appendTo($("<div class='scroll'>").appendTo(root));
                $("<tr>").html(["Landed cost sheet", "From costing", "Landed cost", "Margin", "Quotation", ""].map(h => `<th>${__(h)}</th>`).join("")).appendTo(t);
                for (const l of d.landed) {
                    const q = l.quotation && d.quotations[l.quotation];
                    const tr = $("<tr>").appendTo(t);
                    $("<td>").html(`<a href="${frappe.utils.get_form_link("Landed Cost Sheet", l.name)}">${esc(l.name)}</a>`).appendTo(tr);
                    $("<td>").text(l.source_costing_sheet || "—").appendTo(tr);
                    $("<td class='num'>").text(fmt(l.landed_cost, "PKR")).appendTo(tr);
                    $("<td class='num'>").text(l.margin_percent != null ? `${num(l.margin_percent)} %` : "—").appendTo(tr);
                    $("<td>").html(q ? `<a href="${frappe.utils.get_form_link("Quotation", q.name)}">${esc(q.name)}</a><div class="sub">${esc(__(q.status || ""))} · ${esc(format_currency(q.grand_total, q.currency))}</div>` : "—").appendTo(tr);
                    const a = $("<td>").appendTo(tr);
                    if (!q) btn("Make draft quotation", () => frappe.call({method: "ipsol_comms.services.landed_cost.make_quotation", args: {sheet: l.name}, freeze: true})
                        .then(r => r.message && frappe.set_route("Form", "Quotation", r.message)), "btn-default btn-xs").appendTo(a);
                }
            }
        }
    }

    async function setTech(frm, o, status, note) {
        await frappe.call({method: M + "set_technical", args: {supplier_quotation: o.name, status, note: note || ""}});
        frappe.show_alert({message: __("{0}: {1}", [o.supplier, __(status)]), indicator: status === "Not Acceptable" ? "red" : "green"});
        frm.__ipsolCmp = null;
        render(frm);
    }

    function techDialog(frm, d, o) {
        const dlg = new frappe.ui.Dialog({title: __("Technical evaluation — {0}", [o.supplier]), fields: [
            {fieldtype: "Select", fieldname: "status", label: __("Status"), options: [""].concat(d.tech_states).join("\n"), default: o.tech},
            {fieldtype: "Small Text", fieldname: "note", label: __("Note (deviations, missing certificates, brand, etc.)"), default: o.tech_note},
            {fieldtype: "HTML", options: `<p class="text-muted">${esc(__("Better than spec is acceptable; lower than spec is not. 'Not Acceptable' offers are never picked as lowest."))}</p>`}],
            primary_action_label: __("Save"),
            primary_action: async (v) => {
                await frappe.call({method: M + "set_technical", args: {supplier_quotation: o.name, status: v.status || "", note: v.note || ""}});
                dlg.hide();
                frm.__ipsolCmp = null;
                render(frm);
            }});
        dlg.show();
    }

    window.ipsolComparison = {render};
})();

frappe.ui.form.on("Opportunity", {
    refresh(frm) {
        if (frm.is_new() || !frm.fields_dict.custom_comparison_view) return;
        const tab = (frm.layout && frm.layout.tabs || []).find(t => t.df && t.df.fieldname === "custom_comparison_costing");
        const link = tab && tab.tab_link && tab.tab_link.length ? tab.tab_link
            : $(frm.wrapper).find('[data-fieldname="custom_comparison_costing"]').first();
        frm.__ipsolCmpLoaded = null;
        const show = () => {
            if (frm.__ipsolCmpLoaded === frm.doc.name) return;
            frm.__ipsolCmpLoaded = frm.doc.name;
            window.ipsolComparison.render(frm);
        };
        if (link && link.length) {
            link.off("click.ipsolcmp").on("click.ipsolcmp", show);
            link.find("a, button").off("shown.bs.tab.ipsolcmp").on("shown.bs.tab.ipsolcmp", show);
        }
        if (tab && typeof tab.is_active === "function" && tab.is_active()) show();
    }
});
