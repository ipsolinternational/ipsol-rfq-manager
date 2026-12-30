// Project tab "Company Conversations": one row per task (company), like the RFQ
// supplier tiles. Unread and newest first; a row opens the company's full email
// conversation (reply, reply all, forward, new email) inside the row.
(function () {
    const API = "ipsol_comms.services.project_conversations.";
    const FILTERS = [["all", "All"], ["unread", "Unread"], ["Not Contacted", "Not contacted"],
        ["Awaiting Reply", "Awaiting reply"], ["Replied", "Replied"], ["Documents Requested", "Documents requested"],
        ["Registered", "Registered"], ["Rejected", "Rejected"], ["noemail", "No email yet"]];
    const KIND = {"Not Contacted": "awaiting", "Awaiting Reply": "awaiting", "Replied": "replied",
        "Documents Requested": "clar", "Registered": "offer", "Rejected": "noquote"};
    const api = (m, args) => frappe.call({method: API + m, args: args || {}}).then(r => r.message);
    const matches = (t, f) => f === "all" || (f === "unread" && t.unread > 0) || (f === "noemail" && !t.email) || t.status === f;

    async function taskProxy(frm, task, holder) {
        const doc = await frappe.db.get_doc("Task", task);
        const proxy = Object.create(frm);
        proxy.doc = doc;
        proxy.doctype = "Task";
        proxy.fields_dict = {};
        proxy.is_new = () => false;
        proxy.is_dirty = () => false;
        proxy.reload_doc = () => render(frm);
        return proxy;
    }

    async function render(frm) {
        const c = window.ipsolComms;
        if (!c || frm.is_new()) return;
        const root = c.shell(frm, "custom_ipsol_company_threads"); if (!root) return;
        const project = frm.doc.name;
        const ui = frm.__ipsolProj = frm.__ipsolProj?.project === project ? frm.__ipsolProj
            : {project, filter: "all", query: "", open: null};
        root.empty().append($("<p class='ipsol-muted'>").text(__("Loading company conversations…")));
        let data;
        try { data = await api("project_tiles", {project}); }
        catch (e) { root.empty().text(__("Couldn't load the company conversations.")); return; }
        if (frm.doc.name !== project) return;
        root.empty();
        const top = $("<div class='ipsol-top'>").appendTo(root);
        c.workspaceHeading(top, frm, "Company Conversations");
        const actions = $("<div class='ipsol-actions'>").appendTo(top);
        c.btn("Refresh", () => render(frm), "btn-default btn-sm").appendTo(actions);
        c.btn("Rescan emails", async () => {
            const n = await api("rescan", {project});
            frappe.show_alert({message: __("Searching existing emails for {0} companies…", [n]), indicator: "blue"});
            setTimeout(() => render(frm), 15000);
        }, "btn-default btn-sm").appendTo(actions);

        const counts = data.counts || {};
        const kpis = $("<div class='ipsol-kpis'>").appendTo(root);
        c.kpi(kpis, counts.companies || 0, "Companies");
        c.kpi(kpis, counts["Awaiting Reply"] || 0, "Awaiting reply");
        c.kpi(kpis, (counts["Replied"] || 0) + (counts["Documents Requested"] || 0), "Replied");
        c.kpi(kpis, counts["Registered"] || 0, "Registered");
        c.kpi(kpis, counts.unread || 0, "Unread");
        $("<p class='ipsol-muted ipsol-rfq-note'>").text(__("Emails link by the company's email address or domain (set on each task), the email thread, or by being sent from here. The status moves on by itself; Registered and Rejected are set by hand."))
            .appendTo(root);

        const tiles = data.tiles || [];
        const bar = $("<div class='ipsol-rfq-filters'>").appendTo(root);
        const chips = $("<div class='ipsol-filter-pills'>").appendTo(bar);
        const search = $("<input type='search' class='form-control input-sm'>").val(ui.query)
            .attr("placeholder", __("Search company or email")).appendTo(bar)
            .on("input", () => { ui.query = search.val(); draw(); });
        const list = $("<div class='ipsol-sup-list'>").appendTo(root);
        const rows = new Map();

        function drawChips() {
            chips.empty();
            for (const [key, label] of FILTERS) {
                const n = tiles.filter(t => matches(t, key)).length;
                if (key !== "all" && !n && ui.filter !== key) continue;
                c.btn(`${__(label)} ${n}`, () => { ui.filter = key; drawChips(); draw(); }, "btn-default btn-xs")
                    .attr("aria-pressed", String(ui.filter === key)).appendTo(chips);
            }
        }
        function fillHead(head, t) {
            head.empty();
            const open = ui.open === t.task;
            head.closest(".ipsol-sup-row").attr("class", "ipsol-sup-row ipsol-tk-" + (t.unread ? "unread" : KIND[t.status] || "awaiting"))
                .toggleClass("is-open", open);
            const who = $("<span class='ipsol-sup-who'>").appendTo(head);
            $("<strong>").text(t.company).appendTo(who);
            $("<span class='ipsol-muted'>").text(t.email || __("No email set")).appendTo(who);
            $("<span class='ipsol-status'>").text(__(t.status)).appendTo(head);
            $("<span class='ipsol-badge'>").toggleClass("is-hot", t.unread > 0).text(__("{0} unread", [t.unread])
                + (t.needs_reply ? " · " + __("{0} need reply", [t.needs_reply]) : "")).appendTo(head);
            $("<span class='ipsol-sup-num'>").text(__("{0} received · {1} sent", [t.replies, t.sent]) + (t.has_attachment ? " · 📎" : "")).appendTo(head);
            $("<span class='ipsol-sup-time'>").text(t.last_activity ? (t.last_from_company ? "" : __("Sent") + " ") + c.userTime(t.last_activity)
                : __("Not contacted")).appendTo(head);
            $("<span class='ipsol-sup-extra ipsol-muted'>").text(t.waiting_days ? __("Waiting {0} days", [t.waiting_days])
                : t.due ? __("Due {0}", [frappe.datetime.str_to_user(t.due)]) : "").appendTo(head);
            $("<span class='ipsol-sup-chev' aria-hidden='true'>").text(open ? "▾" : "▸").appendTo(head);
        }
        function rowFor(t) {
            let r = rows.get(t.task);
            if (!r) {
                const row = $("<div class='ipsol-sup-row'>");
                const head = $("<button type='button' class='ipsol-sup-head'>").appendTo(row).on("click", () => toggle(t.task));
                const body = $("<div class='ipsol-sup-body'>").hide().appendTo(row);
                r = {row, head, body, loaded: false};
                rows.set(t.task, r);
            }
            r.t = t; fillHead(r.head, t); return r;
        }
        function draw() {
            const q = String(ui.query || "").trim().toLowerCase();
            const shown = tiles.filter(t => matches(t, ui.filter) && (!q || `${t.company} ${t.email}`.toLowerCase().includes(q)));
            const keep = new Set(shown.map(t => t.task));
            for (const [k, r] of rows) if (!keep.has(k)) r.row.detach();
            for (const t of shown) list.append(rowFor(t).row);
            list.children(".ipsol-empty").remove();
            if (!shown.length) $("<p class='ipsol-muted ipsol-empty'>").text(tiles.length ? __("No companies match this filter.")
                : __("Add tasks (one per company) to this project to start.")).appendTo(list);
        }
        function toggle(task) {
            ui.open = ui.open === task ? null : task;
            for (const [k, r] of rows) {
                const open = k === ui.open;
                r.body.toggle(open); fillHead(r.head, r.t);
                if (open && !r.loaded) { r.loaded = true; fillBody(r); }
            }
        }
        async function fillBody(r) {
            const t = r.t;
            r.body.empty();
            const tools = $("<div class='ipsol-actions'>").appendTo(r.body);
            const pick = $("<select class='form-control input-sm' style='width:auto;display:inline-block'>").appendTo(tools);
            for (const s of data.statuses || []) $("<option>").val(s).text(__(s)).appendTo(pick);
            pick.val(t.status).on("change", async () => {
                await api("set_status", {task: t.task, status: pick.val()});
                c.alert(__("Status set to {0}", [pick.val()])); render(frm);
            });
            c.btn(t.email ? "Edit company emails" : "Add company email", () => frappe.prompt([{fieldtype: "Small Text",
                fieldname: "emails", label: __("Email addresses (comma separated)"), default: t.email, reqd: 1,
                description: __("A company address (not Gmail / Yahoo) also links every email from the same domain.")}],
                async (v) => { await api("set_email", {task: t.task, emails: v.emails});
                    frappe.show_alert({message: __("Saved. Linking this company's existing emails…"), indicator: "green"});
                    setTimeout(() => render(frm), 8000); }, __("Company emails"), __("Save")), "btn-default btn-sm").appendTo(tools);
            c.btn("Open task", () => frappe.set_route("Form", "Task", t.task), "btn-default btn-sm").appendTo(tools);
            const holder = $("<div>").appendTo(r.body);
            try {
                const proxy = await taskProxy(frm, t.task, holder);
                await c.splitView(proxy, null, holder, () => {}, {scope: "Task"});
            } catch (e) { holder.text(__("Couldn't open this company's emails.")); }
        }
        drawChips(); draw();
        if (ui.open && rows.has(ui.open)) { const k = ui.open; ui.open = null; toggle(k); }
    }

    frappe.ui.form.on("Project", {
        refresh(frm) { if (!frm.is_new()) render(frm); },
    });
})();
