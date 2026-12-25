// Case Cockpit tab on Opportunity: the whole case on one screen - trading or indent.
// Stage checklist with the next action, money in/out, profit or commission, alerts and open ToDos.
// Every line links to the tab or document where the work is done.
(function () {
    const esc = (x) => frappe.utils.escape_html(String(x == null ? "" : x));
    const money = (obj) => Object.keys(obj || {}).length ? Object.entries(obj).map(([c, v]) => format_currency(v, c)).join(" + ") : "—";
    const link = (dt, name, text) => `<a href="${frappe.utils.get_form_link(dt, name)}">${esc(text || name)}</a>`;
    const btn = (label, click, cls = "btn-default btn-xs") => $("<button type='button'>").addClass("btn " + cls)
        .text(__(label)).css("margin", "0 4px 4px 0").on("click", (e) => { e.preventDefault(); e.stopPropagation(); click(); });

    function css() {
        if (document.getElementById("ipsol-ck-css")) return;
        $("<style id='ipsol-ck-css'>").text(`
.ipsol-ck .flow{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0}
.ipsol-ck .stage{border:1px solid var(--border-color,#e2e6ed);border-radius:8px;padding:6px 10px;min-width:150px;flex:1;cursor:pointer;font-size:12px}
.ipsol-ck .stage.done{background:#eef8f1;border-color:#bfe3c9}
.ipsol-ck .stage.now{background:#fff6e0;border-color:#f0c35a;box-shadow:0 0 0 2px #f8dc96}
.ipsol-ck .stage.na{opacity:.5}
.ipsol-ck .stage b{display:block;margin-bottom:2px}
.ipsol-ck .bar{height:8px;background:#eef1f5;border-radius:4px;overflow:hidden;margin:4px 0 10px}
.ipsol-ck .bar i{display:block;height:100%;background:#2f9e5a}
.ipsol-ck .next{background:#fff6e0;border:1px solid #f0d48a;border-radius:8px;padding:10px 14px;margin:8px 0;font-size:13px}
.ipsol-ck .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:8px;margin:10px 0}
.ipsol-ck .box{border:1px solid var(--border-color,#e2e6ed);border-radius:8px;padding:8px 12px}
.ipsol-ck .box strong{font-size:15px;display:block}
.ipsol-ck .muted{color:var(--text-muted,#6b7585);font-size:11px}
.ipsol-ck .al{padding:5px 10px;border-radius:6px;margin:4px 0;font-size:12px;cursor:pointer}
.ipsol-ck .al.bad{background:#fbe3e3;color:#a12a2a}.ipsol-ck .al.warn{background:#fff1d6;color:#8a5a00}.ipsol-ck .al.info{background:#eef1f5}
.ipsol-ck table{width:100%;border-collapse:collapse;font-size:12px}
.ipsol-ck th,.ipsol-ck td{border:1px solid var(--border-color,#e2e6ed);padding:5px 7px}`).appendTo(document.head);
    }

    function goTab(frm, fieldname) {
        if (!fieldname) return;
        const tab = (frm.layout && frm.layout.tabs || []).find(t => t.df && t.df.fieldname === fieldname);
        if (tab && typeof tab.set_active === "function") { tab.set_active(); }
        const a = $(frm.wrapper).find(`[data-fieldname="${fieldname}"]`).first();
        (a.is("a, button") ? a : a.find("a, button").first()).trigger("click");
    }

    async function render(frm) {
        const f = frm.fields_dict.custom_cockpit_view;
        if (!f || frm.is_new()) return;
        css();
        const root = (f.$wrapper || $(f.wrapper)).addClass("ipsol-comms ipsol-ck").empty();
        root.closest(".section-body").addClass("ipsol-full-width");
        root.append($("<p class='muted'>").text(__("Loading the case…")));
        const opp = frm.doc.name;
        let d;
        try { d = (await frappe.call({method: "ipsol_comms.services.case_cockpit.case_cockpit", args: {opportunity: opp}})).message; }
        catch (e) { root.empty().text(__("Couldn't load the case cockpit.")); return; }
        if (frm.doc.name !== opp) return;
        root.empty();

        const top = $("<div class='ipsol-top'>").appendTo(root);
        $("<div class='ipsol-workspace-id'>").append($("<small>").text((d.cases || []).join(" · ") || __("No case number yet")))
            .append($("<h4>").text(`${__("Case Cockpit")} — ${d.customer || ""}`))
            .append($("<span>").text(`${d.company || ""} · ${__(d.status || "")}`)).appendTo(top);
        const acts = $("<div class='ipsol-actions'>").appendTo(top);
        const other = d.case_type === "Indent" ? "Trading" : "Indent";
        $("<span class='muted'>").text(`${__("Case type")}: ${__(d.case_type)} `).appendTo(acts);
        btn(`Switch to ${other}`, () => frappe.call({method: "ipsol_comms.services.case_cockpit.set_case_type", args: {opportunity: opp, case_type: other}})
            .then(() => frm.reload_doc())).appendTo(acts);
        btn("Refresh", () => render(frm), "btn-default btn-sm").appendTo(acts);

        // ---- progress + next action
        const fl = d.flow;
        $(`<div class="bar"><i style="width:${fl.progress}%"></i></div>`).appendTo(root);
        if (fl.next) {
            const n = $("<div class='next'>").html(`<b>${__("Next")}: ${esc(__(fl.next.label))}</b> — ${esc(__(fl.next.hint))} `).appendTo(root);
            if (fl.next.tab) btn("Go", () => goTab(frm, fl.next.tab), "btn-primary btn-xs").appendTo(n);
        } else {
            $("<div class='next'>").css({background: "#eef8f1", borderColor: "#bfe3c9"})
                .html(`<b>${__("All stages complete")}</b> — ${__("the case can be closed.")}`).appendTo(root);
        }
        const flow = $("<div class='flow'>").appendTo(root);
        fl.stages.forEach((s, i) => {
            const mark = {done: "✓", now: "▶", todo: "○", na: "–"}[s.state];
            $(`<div class="stage ${s.state}">`).html(`<b>${mark} ${i + 1}. ${esc(__(s.label))}</b><span class="muted">${esc(__(s.state === "done" ? "Done" : s.state === "na" ? "Not needed" : s.hint))}</span>`)
                .on("click", () => goTab(frm, s.tab)).appendTo(flow);
        });

        // ---- money
        const g = $("<div class='grid'>").appendTo(root);
        const box = (title, value, sub) => $("<div class='box'>").append($("<div class='muted'>").text(__(title)))
            .append($("<strong>").text(value)).append(sub ? $("<div class='muted'>").text(sub) : "").appendTo(g);
        const m = d.money || {};
        if (d.pricing === false) {
            box("Prices and margins", __("Managed by admin"));
        } else if (d.case_type === "Indent") {
            box("Commission agreed", money(m.commission));
            box("Net commission (after taxes)", money(m.net_commission));
            box("Commission received", money(m.received));
            box("Commission outstanding", money(m.receivable));
        } else {
            box("Customer orders", money(m.customer_orders));
            box("Supplier orders", money(m.supplier_orders));
            box("Received / still to receive", `${money(m.received)}`, `${__("outstanding")} ${money(m.receivable)}`);
            box("Paid / still to pay", `${money(m.paid)}`, `${__("outstanding")} ${money(m.payable)}`);
            if (d.planned) box("Planned margin (costing)", format_currency(d.planned.margin_amount, d.planned.currency),
                `${Math.round(d.planned.margin_percent || 0)}% ${__("markup")} · ${d.planned.name}`);
        }
        for (const b of d.booked || [])
            box(`Booked profit — ${b.company}`, format_currency(b.profit, b.currency),
                `${__("income")} ${format_currency(b.income, b.currency)} · ${__("cost")} ${format_currency(b.cost, b.currency)} · ${b.margin_percent}%`);

        // ---- alerts + todos
        const cols = $("<div class='grid'>").appendTo(root);
        const al = $("<div class='box'>").append($("<b>").text(__("Needs attention"))).appendTo(cols);
        if (!d.alerts.length) $("<div class='muted'>").text(__("Nothing pending.")).appendTo(al);
        for (const a of d.alerts) $(`<div class="al ${a.level}">`).text(a.text).on("click", () => goTab(frm, a.tab)).appendTo(al);
        const td = $("<div class='box'>").append($("<b>").text(__("Open team tasks"))).appendTo(cols);
        if (!d.todos.length) $("<div class='muted'>").text(__("No open tasks.")).appendTo(td);
        for (const t of d.todos)
            $("<div class='al info'>").html(`${link("ToDo", t.name, frappe.datetime.str_to_user(t.date || "") || "")} · ${esc(t.allocated_to || "")} — ${esc(frappe.utils.html2text ? frappe.utils.html2text(t.description || "") : t.description || "").slice(0, 160)}`).appendTo(td);
        btn("Assign task", () => frappe.new_doc("ToDo", {reference_type: "Opportunity", reference_name: opp})).appendTo(td);

        const c = d.counts;
        $("<div class='muted'>").text(`${c.rfqs} RFQ · ${c.offers} ${__("offers")} (${c.acceptable} ${__("acceptable")}) · ${c.quotations} ${__("quotations")} · ${c.sales_orders} SO · ${c.purchase_orders} PO · ${c.shipments} ${__("shipments")} · ${c.indents} ${__("indents")}`).appendTo(root);
    }

    window.ipsolCockpit = {render, goTab};

    frappe.ui.form.on("Opportunity", {
        refresh(frm) {
            if (frm.is_new() || !frm.fields_dict.custom_cockpit_view) return;
            frm.add_custom_button(__("Case Cockpit"), () => goTab(frm, "custom_cockpit_tab"));
            const tab = (frm.layout && frm.layout.tabs || []).find(t => t.df && t.df.fieldname === "custom_cockpit_tab");
            const a = tab && tab.tab_link && tab.tab_link.length ? tab.tab_link : $(frm.wrapper).find(`[data-fieldname="custom_cockpit_tab"]`).first();
            frm.__ipsolCkLoaded = null;
            const show = () => { if (frm.__ipsolCkLoaded === frm.doc.name) return; frm.__ipsolCkLoaded = frm.doc.name; render(frm); };
            if (a && a.length) { a.off("click.ck").on("click.ck", show); a.find("a, button").off("shown.bs.tab.ck").on("shown.bs.tab.ck", show); }
            if (tab && typeof tab.is_active === "function" && tab.is_active()) show();
        }
    });
})();
