frappe.pages["action-center"].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({parent: wrapper, title: __("Action Center"), single_column: true});
    let scope = "mine";
    const body = $("<div class='ipsol-ac'>").appendTo(page.body);
    page.set_primary_action(__("Refresh"), () => load());
    page.add_inner_button(__("Mine"), () => { scope = "mine"; load(); });
    page.add_inner_button(__("Whole team"), () => { scope = "all"; load(); });
    const LEVELS = [["overdue", __("Overdue - do it now"), "red"], ["today", __("Due today"), "orange"],
                    ["soon", __("Coming up"), "blue"]];
    function load() {
        body.html(`<div class="text-muted">${__("Loading...")}</div>`);
        frappe.call({method: "ipsol_comms.services.actions.my_actions", args: {scope}}).then(r => {
            const data = r.message || {actions: [], counts: {}};
            body.empty();
            const head = $("<div class='ipsol-ac-head'>").appendTo(body);
            LEVELS.forEach(([lvl, label, color]) => $(`<span class="indicator-pill ${color}">`)
                .text(`${label}: ${data.counts[lvl] || 0}`).appendTo(head));
            if (!data.actions.length) {
                $("<div class='ipsol-ac-empty'>").text(__("Nothing urgent. Well done.")).appendTo(body);
                return;
            }
            LEVELS.forEach(([lvl, label, color]) => {
                const items = data.actions.filter(a => a.level === lvl);
                if (!items.length) return;
                $(`<h5 class="ipsol-ac-title ${color}">`).text(label).appendTo(body);
                items.forEach(a => {
                    const row = $(`<div class="ipsol-ac-row ${lvl}">`).appendTo(body);
                    $("<div class='ipsol-ac-main'>").append($("<b>").text(a.title))
                        .append(a.detail ? $("<div class='text-muted'>").text(a.detail) : "").appendTo(row);
                    $("<div class='ipsol-ac-meta'>").text([a.due ? __("Due {0}", [frappe.datetime.str_to_user(a.due)]) : "",
                        scope === "all" && a.owner ? a.owner : ""].filter(Boolean).join(" · ")).appendTo(row);
                    $("<button class='btn btn-sm btn-default'>").text(__("Open {0}", [__(a.doctype)]))
                        .on("click", () => a.name ? frappe.set_route("Form", a.doctype, a.name) : frappe.set_route("List", a.doctype)).appendTo(row);
                });
            });
        });
    }
    load();
};
