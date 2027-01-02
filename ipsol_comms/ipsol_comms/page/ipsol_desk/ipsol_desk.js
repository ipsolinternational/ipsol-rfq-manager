/* IPSOL Desk: every app on one screen with live counts, and the open Agent Questions
   answered right here. Refreshes on realtime changes and every 60 seconds. */
frappe.pages["ipsol-desk"].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({parent: wrapper, title: __("IPSOL Desk"), single_column: true});
    const esc = (x) => frappe.utils.escape_html(String(x == null ? "" : x));
    let company = localStorage.getItem("ipsol_desk_company") || "";
    let timer = null, busy = false, pending = false;
    const root = $("<div class='ipsol-desk'>").appendTo(page.body);
    page.set_primary_action(__("Refresh"), () => load(), "refresh");
    page.add_inner_button(__("Classic desktop"), () => frappe.set_route(""));

    const L = (dt, filters) => ({route: ["List", dt], filters, dt});
    const GROUPS = [
        ["Sales & CRM", "#1F3A6B", "#E4EAF5", [
            ["Opportunities", "OP", L("Opportunity", {status: "Open"}), "opportunities"],
            ["Leads", "LD", L("Lead")], ["Customers", "CU", L("Customer")],
            ["Costing sheets", "CS", L("Costing Sheet", {docstatus: 0}), "costing_draft"],
            ["Quotations to approve", "QT", L("Quotation", {docstatus: 0}), "quotations_draft"],
            ["Sales orders open", "SO", L("Sales Order", {status: ["in", ["To Deliver and Bill", "To Deliver", "To Bill"]]}), "sales_orders_open"],
            ["Customer visits", "VI", L("Customer Visit")]]],
        ["Procurement", "#2C7A5B", "#E2F2EA", [
            ["RFQs (draft)", "RF", L("Request for Quotation", {docstatus: 0}), "rfqs_draft"],
            ["All RFQs", "RQ", L("Request for Quotation")],
            ["Supplier offers to review", "SQ", L("Supplier Quotation", {docstatus: 0}), "supplier_quotations_draft"],
            ["POs to receive", "PO", L("Purchase Order", {status: ["in", ["To Receive and Bill", "To Receive"]]}), "pos_to_receive"],
            ["Suppliers", "SU", L("Supplier", {disabled: 0})],
            ["Finder suppliers", "SF", L("Supplier", {owner: "claude.agent@ipsol-intl.com"})]]],
        ["Email & agent", "#C55F1E", "#FBEADF", [
            ["Action Center", "AC", {route: ["action-center"]}, "urgent"],
            ["Agent questions", "AQ", L("IPSOL Agent Question", {status: "Open"}), "questions"],
            ["Unread emails (14 days)", "EM", L("Communication", {sent_or_received: "Received", seen: 0}), "unread_emails"],
            ["Email queue / errors", "ED", L("IPSOL Email Delivery", {state: ["in", ["Pending", "Error"]]}), "email_queue"]]],
        ["Accounts & FBR", "#6A4BA3", "#EEE8F7", [
            ["Invoices overdue", "SI", L("Sales Invoice", {docstatus: 1, outstanding_amount: [">", 0], due_date: ["<", frappe.datetime.get_today()]}), "invoices_overdue"],
            ["Bills unpaid", "PI", L("Purchase Invoice", {docstatus: 1, outstanding_amount: [">", 0]}), "bills_unpaid"],
            ["Payments", "PE", L("Payment Entry")], ["Journal entries", "JE", L("Journal Entry")],
            ["Letters of credit", "LC", L("Letter of Credit"), "lc_open"],
            ["Expense claims (draft)", "EC", L("Expense Claim", {docstatus: 0}), "expense_draft"]]],
        ["Stock & logistics", "#2B6C8F", "#E0EEF5", [
            ["Items", "IT", L("Item")], ["Stock balance", "SB", {route: ["query-report", "Stock Balance"], dt: "Bin"}],
            ["Purchase receipts", "PR", L("Purchase Receipt")], ["Delivery notes", "DN", L("Delivery Note")],
            ["Trade files", "TF", L("Trade File")], ["Shipment files", "SH", L("Shipment File")]]],
        ["People & office", "#5B6780", "#ECEFF4", [
            ["Employees", "EP", L("Employee")], ["Salary slips", "SS", L("Salary Slip")],
            ["Expense entries", "EE", L("Expense Entry")], ["Users", "US", L("User"), null, true]]]
    ];

    function go(t) {
        if (t.filters) frappe.route_options = t.filters;
        frappe.set_route(...t.route);
    }

    function render(data) {
        const c = data.counts || {};
        root.empty();
        // top: greeting, company switch, quick actions
        const top = $(`<div class="ipd-top"><div><h2>${esc(__("Hello, {0}", [data.user]))}</h2>
            <div class="text-muted">${esc(__("Live - updates by itself"))} · ${esc(frappe.datetime.now_time().slice(0, 5))}</div></div></div>`).appendTo(root);
        const sw = $("<div class='ipd-switch'>").appendTo(top);
        [["", __("Both companies")]].concat((data.companies || []).map(x => [x, x.split(" ")[0]])).forEach(([val, label]) =>
            $("<button type='button' class='btn btn-sm'>").toggleClass("btn-primary", company === val)
                .toggleClass("btn-default", company !== val).text(label)
                .on("click", () => { company = val; localStorage.setItem("ipsol_desk_company", val); load(); }).appendTo(sw));
        const qa = $("<div class='ipd-quick'>").appendTo(top);
        [["New opportunity", "Opportunity"], ["New RFQ", "Request for Quotation"], ["New quotation", "Quotation"]].forEach(([l, dt]) => {
            if (frappe.model.can_create(dt)) $("<button type='button' class='btn btn-sm btn-default'>").text("+ " + __(l))
                .on("click", () => frappe.new_doc(dt)).appendTo(qa);
        });

        // needs you
        const kp = $("<div class='ipd-kpis'>").appendTo(root);
        [["questions", "Agent questions", "Answer below", () => $(".ipd-q")[0]?.scrollIntoView({behavior: "smooth"})],
         ["quotations_draft", "Quotations to approve", "Drafts from supplier offers", () => go(L("Quotation", {docstatus: 0}))],
         ["supplier_quotations_draft", "Supplier offers to review", "Captured at :05 and :35", () => go(L("Supplier Quotation", {docstatus: 0}))],
         ["urgent", "Urgent actions", "Overdue and due today", () => frappe.set_route("action-center")]].forEach(([k, label, note, fn]) => {
            if (c[k] === undefined) return;
            $(`<button type="button" class="ipd-kpi${k === "questions" && c[k] ? " hot" : ""}"><span>${esc(__(label))}</span>
               <b>${c[k] >= 1000 ? "999+" : c[k]}</b><small>${esc(__(note))}</small></button>`).on("click", fn).appendTo(kp);
        });

        // agent questions, answered in place
        const qs = data.questions || [];
        if (c.questions !== undefined) {
            const box = $(`<div class="ipd-q"><h4>${esc(__("Agent questions"))} <span class="badge">${qs.length}</span></h4></div>`).appendTo(root);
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
        GROUPS.forEach(([name, color, soft, apps]) => {
            const shown = apps.filter(([, , t, , admin]) => (!admin || frappe.user.has_role("System Manager"))
                && (!t.dt || frappe.model.can_read(t.dt)));
            if (!shown.length) return;
            const sec = $(`<div class="ipd-group"><h5><i style="background:${color}"></i>${esc(__(name))}</h5><div class="ipd-apps"></div></div>`).appendTo(root);
            shown.forEach(([label, ab, t, key]) => {
                const n = key ? c[key] : undefined;
                $(`<button type="button" class="ipd-app"><span class="ipd-ab" style="background:${soft};color:${color}">${esc(ab)}</span>
                   <span class="ipd-name">${esc(__(label))}</span>${n ? `<span class="ipd-n">${n >= 1000 ? "999+" : n}</span>` : ""}</button>`)
                    .on("click", () => go(t)).appendTo(sec.find(".ipd-apps"));
            });
        });
    }

    function load() {
        if (busy) { pending = true; return; }
        busy = true;
        frappe.call({method: "ipsol_comms.services.desk.summary", args: {company: company || null}})
            .then(r => render(r.message || {}))
            .always(() => { busy = false; if (pending) { pending = false; setTimeout(load, 500); } });
    }

    let soon = null;
    frappe.realtime.on("ipsol_desk_refresh", () => {
        if (frappe.get_route()[0] !== "ipsol-desk") return;
        clearTimeout(soon); soon = setTimeout(load, 4000);
    });
    wrapper.ipsolDeskLoad = load;
    timer = setInterval(() => { if (frappe.get_route()[0] === "ipsol-desk" && !document.hidden) load(); }, 60000);
    load();
};

frappe.pages["ipsol-desk"].on_page_show = function (wrapper) {
    if (wrapper.ipsolDeskLoad) wrapper.ipsolDeskLoad();
};
