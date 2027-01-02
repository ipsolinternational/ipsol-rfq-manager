/* IPSOL Desk: every app on one screen with live counts, and the open Agent Questions
   answered right here. Refreshes on realtime changes and every 60 seconds. */
frappe.pages["ipsol-desk"].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({parent: wrapper, title: __("IPSOL Desk"), single_column: true});
    const esc = (x) => frappe.utils.escape_html(String(x == null ? "" : x));
    let company = localStorage.getItem("ipsol_desk_company") || "";
    let timer = null, busy = false, pending = false, soon = null;
    const root = $("<div class='ipsol-desk'>").appendTo(page.body);
    page.add_inner_button(__("Refresh"), () => load());
    page.add_inner_button(__("Classic desktop"), () => { sessionStorage.setItem("ipsol_desk_classic", "1"); frappe.set_route(""); });

    const L = (dt, filters) => ({route: ["List", dt], filters, dt});
    const Q = (name, filters) => ({route: ["query-report", name], filters, report: name});
    const GROUPS = [
        ["Sales & CRM", "customers, cases and quotations", "#1F3A6B", "#E4EAF5", [
            ["Opportunities", "OP", L("Opportunity", {status: "Open"}), "opportunities"],
            ["Case files", "CC", L("Trade File")],
            ["Leads", "LD", L("Lead")], ["Customers", "CU", L("Customer")],
            ["Quotations", "QT", L("Quotation", {docstatus: 0, workflow_state: "Pending Approval"}), "quotations_draft"],
            ["Costing sheets", "CS", L("Costing Sheet")],
            ["Sales orders", "SO", L("Sales Order", {status: ["in", ["To Deliver and Bill", "To Deliver", "To Bill"]]}), "sales_orders_open"],
            ["Visits", "VI", L("Customer Visit")]]],
        ["Procurement", "RFQs, supplier offers and POs", "#2C7A5B", "#E2F2EA", [
            ["RFQs", "RF", L("Request for Quotation"), "rfqs_draft"],
            ["Supplier quotations", "SQ", L("Supplier Quotation", {docstatus: 0}), "supplier_quotations_draft"],
            ["Purchase orders", "PO", L("Purchase Order", {status: ["in", ["To Receive and Bill", "To Receive"]]}), "pos_to_receive"],
            ["Suppliers", "SU", L("Supplier", {disabled: 0})],
            ["Supplier finder", "SF", L("Supplier", {owner: "claude.agent@ipsol-intl.com"})],
            ["Supplier groups", "SG", L("Supplier Group")]]],
        ["Email & agent", "conversations and Claude agent", "#E0702A", "#FBEADF", [
            ["Action center", "AC", {route: ["action-center"]}, "urgent"],
            ["Conversations", "CV", L("Communication", {sent_or_received: "Received", seen: 0}), "unread_emails"],
            ["Agent questions", "AQ", L("IPSOL Agent Question", {status: "Open"}), "questions"],
            ["Email delivery", "ED", L("IPSOL Email Delivery", {state: ["in", ["Pending", "Error"]]}), "email_queue"],
            ["Approvals", "AP", L("IPSOL Agent Question", {status: "Open", kind: "Approval"}), "approvals"]]],
        ["Accounts & FBR", "invoices, payments and tax", "#6A4BA3", "#EEE8F7", [
            ["Sales invoices", "SI", L("Sales Invoice", {docstatus: 1, outstanding_amount: [">", 0], due_date: ["<", frappe.datetime.get_today()]}), "invoices_overdue"],
            ["Purchase invoices", "PI", L("Purchase Invoice", {docstatus: 1, outstanding_amount: [">", 0]}), "bills_unpaid"],
            ["Payments", "PE", L("Payment Entry")], ["Journal entries", "JE", L("Journal Entry")],
            ["FBR invoices", "FB", L("Sales Invoice", {company: "IPSOL INTERNATIONAL (PRIVATE) LIMITED"})],
            ["LC & payment docs", "LC", L("Letter of Credit"), "lc_open"],
            ["Advance payments", "BG", L("Advance Payment")]]],
        ["Stock & logistics", "IPSOL warehouse and shipments", "#2B6C8F", "#E0EEF5", [
            ["IPSOL warehouse", "WH", L("Warehouse")], ["Items", "IT", L("Item")],
            ["Stock balance", "SB", Q("Stock Balance")],
            ["Purchase receipts", "PR", L("Purchase Receipt")], ["Delivery notes", "DN", L("Delivery Note")],
            ["Shipments & freight", "SH", L("Shipment File")]]],
        ["People & office", "team, salaries and expenses", "#5B6780", "#ECEFF4", [
            ["Employees", "EM", L("Employee")], ["Salary slips", "SS", L("Salary Slip")],
            ["Expense claims", "EC", L("Expense Claim", {docstatus: 0}), "expense_draft"],
            ["Office fund", "OF", L("Expense Entry")], ["Users & roles", "UR", L("User"), null, true]]],
        ["Reports", "numbers at a glance", "#1F3A6B", "#E4EAF5", [
            ["Pipeline", "PL", L("Opportunity", {status: "Open"})],
            ["Receivables", "AR", Q("Accounts Receivable")], ["Payables", "AP", Q("Accounts Payable")],
            ["Monthly expenses", "ME", Q("Profit and Loss Statement")],
            ["Budget", "BU", L("Budget")]]]
    ];

    function go(t) {
        if (t.filters) frappe.route_options = t.filters;
        frappe.set_route(...t.route);
    }

    function render(data) {
        const c = data.counts || {};
        root.empty();
        // navy bar: brand, company switch, search, urgent, user
        const bar = $(`<div class="ipd-bar"><div class="ipd-brand"><span>IP</span>IPSOL | NIKEON ERP</div></div>`).appendTo(root);
        const sw = $("<div class='ipd-switch'>").appendTo(bar);
        const short = (x) => /nikeon/i.test(x) ? "NIKEON (AED/USD)" : /ipsol/i.test(x) ? "IPSOL (PKR)" : x;
        [["", __("Both companies")]].concat((data.companies || []).map(x => [x, short(x)])).forEach(([val, label]) =>
            $("<button type='button'>").toggleClass("on", company === val).text(label)
                .on("click", () => { company = val; localStorage.setItem("ipsol_desk_company", val); load(); }).appendTo(sw));
        // real search box in the blue bar, using ERPNext's own search (same results as the top search)
        const sbox = $(`<label class="ipd-search"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg></label>`).appendTo(bar);
        const sin = $(`<input type="text" id="ipd-search-input" autocomplete="off" aria-label="${esc(__("Search"))}" placeholder="${esc(__("Search case, RFQ, supplier, customer, invoice… (Ctrl + K)"))}">`).appendTo(sbox);
        try {
            if (frappe.search && frappe.search.AwesomeBar) new frappe.search.AwesomeBar().setup("#ipd-search-input");
        } catch (e) { /* fall back to Enter below */ }
        sin.on("keydown", (e) => {
            if (e.key !== "Enter" || $(".awesomplete li[aria-selected='true']").length) return;
            const q = sin.val().trim();
            if (!q) return;
            if (frappe.searchdialog && frappe.searchdialog.search) frappe.searchdialog.search.init_search(q, "global_search");
            else frappe.set_route("List", "Opportunity", {name: ["like", "%" + q + "%"]});
        });
        if (c.urgent !== undefined) $(`<button type="button" class="ipd-urgent">▲ ${c.urgent} ${esc(__("urgent"))}</button>`)
            .on("click", () => frappe.set_route("action-center")).appendTo(bar);
        $(`<span class="ipd-me">${esc(frappe.get_abbr(data.user || ""))}</span>`).appendTo(bar);

        const inner = $("<div class='ipd-inner'>").appendTo(root);
        // greeting and quick actions
        const h = new Date().getHours();
        const hello = h < 12 ? __("Good morning") : h < 17 ? __("Good afternoon") : __("Good evening");
        const top = $(`<div class="ipd-top"><div><h2>${esc(hello)}, ${esc((data.user || "").split(" ")[0])}</h2>
            <div class="text-muted">${esc(__("Showing {0}", [company ? short(company) : __("Both companies")]))} · ${esc(__("what needs you first, then every app in one place."))} <span class="ipd-live">● ${esc(__("Live"))} ${esc(frappe.datetime.now_time().slice(0, 5))}</span></div></div></div>`).appendTo(inner);
        const qa = $("<div class='ipd-quick'>").appendTo(top);
        $("<button type='button' class='ipd-ghost'>").text(__("Refresh")).on("click", () => load(true)).appendTo(qa);
        $("<button type='button' class='ipd-ghost'>").text(__("Classic desktop")).on("click", () => { sessionStorage.setItem("ipsol_desk_classic", "1"); frappe.set_route(""); }).appendTo(qa);
        [["New opportunity", "Opportunity"], ["New RFQ", "Request for Quotation"], ["New quotation", "Quotation"]].forEach(([l, dt]) => {
            if (frappe.model.can_create(dt)) $("<button type='button'>").text("+ " + __(l))
                .on("click", () => frappe.new_doc(dt)).appendTo(qa);
        });

        // needs you
        const kp = $("<div class='ipd-kpis'>").appendTo(inner);
        [["questions", "Agent questions to answer", "Approvals and major decisions only", () => $(".ipd-q")[0]?.scrollIntoView({behavior: "smooth"})],
         ["quotations_draft", "Quotations to approve", "Pending your approval", () => go(L("Quotation", {docstatus: 0, workflow_state: "Pending Approval"}))],
         ["supplier_quotations_draft", "Supplier offers waiting", "Drafts on cases still collecting offers", () => go(L("Supplier Quotation", {docstatus: 0}))],
         ["unread_emails", "Customer emails to read", "Unread, last 14 days", () => go(L("Communication", {sent_or_received: "Received", seen: 0}))]].forEach(([k, label, note, fn]) => {
            if (c[k] === undefined) return;
            $(`<button type="button" class="ipd-kpi${k === "questions" && c[k] ? " hot" : ""}"><span>${esc(__(label))}</span>
               <b>${c[k] >= 1000 ? "999+" : c[k]}</b><small>${esc(__(note))}</small></button>`).on("click", fn).appendTo(kp);
        });

        // agent questions, answered in place
        const qs = data.questions || [];
        if (c.questions !== undefined) {
            const box = $(`<div class="ipd-q"><h4>${esc(__("Agent questions"))} <span class="badge">${qs.length}</span></h4></div>`).appendTo(inner);
            if (!qs.length) $(`<div class="text-muted">${esc(__("Nothing waiting for you."))}</div>`).appendTo(box);
            qs.forEach(q => {
                const card = $(`<div class="ipd-qc ${esc((q.kind || "").toLowerCase())}">
                    <div class="ipd-qh"><span class="indicator-pill ${q.kind === "Approval" ? "orange" : q.kind === "Question" ? "blue" : "gray"}">${esc(__(q.kind || "Question"))}</span>
                    <b>${esc(q.subject)}</b>${q.case ? `<a class="ipd-case">${esc(q.case)}</a>` : ""}</div>
                    <div class="ipd-qt">${esc(q.question || "").replace(/\n/g, "<br>")}</div></div>`).appendTo(box);
                card.find(".ipd-case").on("click", () => frappe.set_route("Form", "Opportunity", q.case));
                if (q.suggested_answer) $(`<div class="ipd-sug">${esc(__("Suggested"))}: ${esc(q.suggested_answer)}</div>`).appendTo(card);
                const row = $("<div class='ipd-qa'>").appendTo(card);
                const input = $(`<textarea class="form-control" rows="1" placeholder="${esc(__("Your answer"))}">`).appendTo(row);
                const future = $(`<label class="ipd-fut"><input type="checkbox"> ${esc(__("Same in future cases"))}</label>`).appendTo(row);
                const send = (text) => frappe.call({method: "ipsol_comms.services.desk.answer_question",
                    args: {name: q.name, answer: text, apply_in_future: future.find("input").is(":checked") ? 1 : 0}})
                    .then(() => { frappe.show_alert({message: __("Answer saved - Claude will act on it"), indicator: "green"}); card.slideUp(150); });
                if (q.suggested_answer) $("<button type='button' class='btn btn-sm btn-primary'>").text(__("Use suggestion"))
                    .on("click", () => send(q.suggested_answer)).appendTo(row);
                $("<button type='button' class='btn btn-sm btn-default'>").text(__("Send answer"))
                    .on("click", () => input.val().trim() ? send(input.val()) : frappe.msgprint(__("Write an answer first."))).appendTo(row);
                $("<button type='button' class='btn btn-sm btn-link'>").text(__("Open"))
                    .on("click", () => q.reference_doctype && q.reference_name
                        ? frappe.set_route("Form", q.reference_doctype, q.reference_name)
                        : frappe.set_route("Form", "IPSOL Agent Question", q.name)).appendTo(row);
            });
        }

        // every app, with live counts
        GROUPS.forEach(([name, hint, color, soft, apps]) => {
            const shown = apps.filter(([, , t, , admin]) => (!admin || frappe.user.has_role("System Manager"))
                && (!t.dt || frappe.model.can_read(t.dt)) && (!t.report || frappe.model.can_get_report?.(t.report) !== false));
            if (!shown.length) return;
            const sec = $(`<div class="ipd-group"><h5><i style="background:${color}"></i>${esc(__(name))} <small>${esc(__(hint))}</small></h5><div class="ipd-apps"></div></div>`).appendTo(inner);
            shown.forEach(([label, ab, t, key]) => {
                const n = key ? c[key] : undefined;
                $(`<button type="button" class="ipd-app"><span class="ipd-ab" style="background:${soft};color:${color}">${esc(ab)}</span>
                   <span class="ipd-name">${esc(__(label))}</span>${n ? `<span class="ipd-n">${n >= 1000 ? "999+" : n}</span>` : ""}</button>`)
                    .on("click", () => go(t)).appendTo(sec.find(".ipd-apps"));
            });
        });
    }

    // never refresh under someone typing: search text or an answer would be lost
    const typing = () => {
        const a = document.activeElement;
        if (a && root[0].contains(a) && /INPUT|TEXTAREA/.test(a.tagName)) return true;
        return root.find("textarea").toArray().some(t => t.value.trim());
    };
    function load(force) {
        if (!force && typing()) { clearTimeout(soon); soon = setTimeout(load, 15000); return; }
        if (busy) { pending = true; return; }
        busy = true;
        frappe.call({method: "ipsol_comms.services.desk.summary", args: {company: company || null}})
            .then(r => render(r.message || {}))
            .always(() => { busy = false; if (pending) { pending = false; setTimeout(load, 500); } });
    }

    frappe.realtime.on("ipsol_desk_refresh", () => {
        if (frappe.get_route()[0] !== "ipsol-desk") return;
        clearTimeout(soon); soon = setTimeout(load, 4000);
    });
    wrapper.ipsolDeskLoad = load;
    timer = setInterval(() => { if (frappe.get_route()[0] === "ipsol-desk" && !document.hidden) load(); }, 60000);
    document.body.classList.add("ipsol-desk-on");
    load();
};

frappe.pages["ipsol-desk"].on_page_show = function (wrapper) {
    document.body.classList.add("ipsol-desk-on");
    if (wrapper.ipsolDeskLoad) wrapper.ipsolDeskLoad();
};

frappe.pages["ipsol-desk"].on_page_hide = function () {
    document.body.classList.remove("ipsol-desk-on");
};

// leaving the desk by any route also brings the sidebar back
$(document).on("page-change", () => {
    if ((frappe.get_route() || [])[0] !== "ipsol-desk") document.body.classList.remove("ipsol-desk-on");
});
