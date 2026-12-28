const IPSOL_CASE_EXITS = ["Lost", "Dropped / No Bid", "On Hold"];

function ipsolCaseProgress(frm) {
    if (frm.is_new()) return;
    frappe.call({method: "ipsol_comms.services.cases.case_summary", args: {opportunity: frm.doc.name}})
        .then(r => {
            const s = r.message;
            if (!s) return;
            const esc = frappe.utils.escape_html;
            const exitNow = IPSOL_CASE_EXITS.includes(s.status) || s.status === "Offer Expired";
            const steps = s.stages.map((name, i) => {
                const n = i + 1;
                const state = n < s.rank ? "done" : (n === s.rank ? "now" : "next");
                return `<span class="ipsol-case-step ${state}" title="${esc(name)}">${n}. ${esc(name)}</span>`;
            }).join("");
            const since = s.since ? ` · since ${frappe.datetime.str_to_user(s.since)}` : "";
            const badge = exitNow ? `<span class="ipsol-case-exit">${esc(s.status)}</span>` : "";
            const reason = s.reason && exitNow ? `<div class="ipsol-case-reason">${esc(s.reason)}</div>` : "";
            frm.dashboard.set_headline(
                `<div class="ipsol-case"><div class="ipsol-case-head"><b>${esc(s.case_no || "No case no.")}</b>` +
                ` · Case status: <b>${esc(s.status)}</b>${since} ${badge}</div>` +
                `<div class="ipsol-case-steps">${steps}</div>${reason}</div>`);
        });
}

function ipsolCaseExit(frm, status) {
    const d = new frappe.ui.Dialog({
        title: __("Mark case: {0}", [status]),
        fields: [{fieldname: "reason", fieldtype: "Small Text", reqd: 1,
                  label: status === "On Hold" ? __("Reason and review date") : __("Reason"),
                  description: status === "Lost" ? __("Price, delivery, specs or competitor; add the competitor price if known.") : ""}],
        primary_action_label: __("Save"),
        primary_action(values) {
            frappe.call({method: "ipsol_comms.services.cases.set_case_exit",
                         args: {opportunity: frm.doc.name, exit_status: status, reason: values.reason}})
                .then(() => { d.hide(); frm.reload_doc(); });
        }
    });
    d.show();
}

frappe.ui.form.on("Opportunity", {
    refresh(frm) {
        ipsolCaseProgress(frm);
        if (!frm.is_new() && frappe.model.can_delete("Opportunity")) {
            frm.add_custom_button(__("Delete Inquiry (duplicate)"), () => ipsolDeleteInquiry(frm), __("Case"));
        }
        if (!frm.is_new()) {
            frm.add_custom_button(__("Link Existing Quotation"), () => frappe.prompt(
                {fieldname: "quotation", fieldtype: "Link", options: "Quotation", label: __("Quotation"), reqd: 1,
                    get_query: () => ({filters: {party_name: frm.doc.party_name, company: frm.doc.company,
                        docstatus: ["<", 2]}})},
                v => frappe.call({method: "ipsol_comms.services.cases.link_quotation",
                    args: {opportunity: frm.doc.name, quotation: v.quotation}, freeze: true})
                    .then(() => frm.reload_doc()),
                __("Link a quotation already sent"), __("Link")), __("Case"));
        }
        if (!frm.is_new()) {
            const status = frm.doc.custom_case_status;
            IPSOL_CASE_EXITS.forEach(s => {
                if (status !== s) frm.add_custom_button(__(s === "On Hold" ? "Put On Hold" : "Mark " + s),
                    () => ipsolCaseExit(frm, s), __("Case"));
            });
            if (IPSOL_CASE_EXITS.includes(status)) {
                frm.add_custom_button(__("Reopen Case"), () =>
                    frappe.call({method: "ipsol_comms.services.cases.reopen_case", args: {opportunity: frm.doc.name}})
                        .then(() => frm.reload_doc()), __("Case"));
            }
            if ((frm.doc.company || "").startsWith("IPSOL")) {
                if (frm.doc.custom_linked_inquiry) {
                    frm.add_custom_button(__("Open NIKEON Inquiry"), () =>
                        frappe.set_route("Form", "Opportunity", frm.doc.custom_linked_inquiry), __("Case"));
                    frm.add_custom_button(__("Landed Cost (PKR)"), () =>
                        frappe.db.get_value("Landed Cost Sheet", {opportunity: frm.doc.name}, "name").then(r => {
                            const n = r.message && r.message.name;
                            if (n) frappe.set_route("Form", "Landed Cost Sheet", n);
                            else frappe.msgprint(__("NIKEON creates it from its costing sheet with 'Send to IPSOL'."));
                        }), __("Case"));
                } else {
                    frm.add_custom_button(__("Source via NIKEON (import)"), () => frappe.confirm(
                        __("Create a NIKEON inquiry (customer IPSOL) with these items, so NIKEON asks suppliers and quotes IPSOL CIF / CIP?"),
                        () => frappe.call({method: "ipsol_comms.services.landed_cost.source_via_nikeon",
                            args: {opportunity: frm.doc.name}, freeze: true})
                            .then(r => { frm.reload_doc(); r.message && frappe.show_alert({message: __("NIKEON inquiry {0} created", [r.message]), indicator: "green"}); })),
                        __("Case"));
                }
            } else if (frm.doc.custom_linked_inquiry) {
                frm.add_custom_button(__("Open IPSOL Inquiry"), () =>
                    frappe.set_route("Form", "Opportunity", frm.doc.custom_linked_inquiry), __("Case"));
            }
            frm.add_custom_button(__("Create Costing"), () =>
                frappe.call({method: "ipsol_comms.services.costing.make_costing_sheet",
                             args: {opportunity: frm.doc.name}, freeze: true,
                             freeze_message: __("Loading supplier offers...")})
                    .then(r => r.message && frappe.set_route("Form", "Costing Sheet", r.message)), __("Case"));
            if (!frm.doc.custom_case_no) {
                frm.add_custom_button(__("Give Case Number"), () =>
                    frappe.call({method: "ipsol_comms.services.cases.create_case_number",
                                 args: {opportunity: frm.doc.name}}).then(() => frm.reload_doc()), __("Case"));
            }
        }
        if (frm.is_new() || !window.ipsolComms) return;
        frm.add_custom_button(__("Compose Customer Email"), () =>
            window.ipsolComms.compose(frm,"Opportunity",null,null,"new"), __("Communication"));
        frm.add_custom_button(__("Team Dashboard"), () =>
            window.ipsolComms.dashboard("Opportunity",frm.doc.company), __("Management"));
        frm.add_custom_button(__("Push to Team"), () =>
            window.ipsolComms.assign("Opportunity",frm.doc.name), __("Management"));
        if (!frm.is_dirty()) window.ipsolComms.renderCustomer(frm);
        ipsolRfqTab(frm);
    }
});

// RFQ Supplier Conversation tab: badge on every open, full list only when the tab is opened.
function ipsolRfqTab(frm) {
    const api = window.ipsolComms;
    if (frm.is_new() || !api || !api.renderOpportunityRFQs || !frm.fields_dict.custom_rfq_supplier_threads) return;
    const tab = (frm.layout && frm.layout.tabs || []).find(t => t.df && t.df.fieldname === "custom_rfq_supplier_conversation");
    const link = tab && tab.tab_link && tab.tab_link.length ? tab.tab_link
        : $(frm.wrapper).find('[data-fieldname="custom_rfq_supplier_conversation"]').first();
    frm.__ipsolRfqTabLoaded = null;
    const show = () => {
        if (frm.__ipsolRfqTabLoaded === frm.doc.name) return;
        frm.__ipsolRfqTabLoaded = frm.doc.name;
        api.renderOpportunityRFQs(frm);
    };
    if (link && link.length) {
        link.off("click.ipsolrfq").on("click.ipsolrfq", show);
        link.find("a, button").off("shown.bs.tab.ipsolrfq").on("shown.bs.tab.ipsolrfq", show);
    }
    if (tab && typeof tab.is_active === "function" && tab.is_active()) show();
    else api.rfqTabBadge(frm);
}

frappe.realtime.on("ipsol_case_status", data => {
    const frm = window.cur_frm;
    if (frm && frm.doctype === "Opportunity" && frm.doc.name === data.opportunity && !frm.is_dirty())
        frm.reload_doc();
});


function ipsolDeleteInquiry(frm) {
    frappe.call({method: "ipsol_comms.services.opportunity_cleanup.deletion_preview",
        args: {opportunity: frm.doc.name}, freeze: true}).then(r => {
        const p = r.message || {};
        if ((p.blockers || []).length) {
            frappe.msgprint({title: __("Cancel these first"), indicator: "red",
                message: __("This inquiry has submitted orders / accounting documents:") + "<br>" + p.blockers.join("<br>")});
            return;
        }
        const docs = Object.entries(p.documents || {}).map(([dt, names]) => `${dt}: ${names.join(", ")}`);
        const lines = [
            __("Case number: {0}", [p.case_no || "-"]),
            __("Emails deleted: {0}", [p.emails || 0]) + (p.emails_kept ? " " + __("({0} kept: they also belong to another inquiry / RFQ)", [p.emails_kept]) : ""),
        ].concat(docs.length ? [__("Also deleted (submitted ones are cancelled first):")].concat(docs) : []);
        frappe.confirm(__("Permanently delete {0} and everything below? This cannot be undone.", [frm.doc.name])
            + "<br><br>" + lines.join("<br>"), () =>
            frappe.call({method: "frappe.client.delete", args: {doctype: "Opportunity", name: frm.doc.name},
                freeze: true, freeze_message: __("Deleting...")}).then(() => {
                frappe.show_alert({message: __("{0} deleted", [frm.doc.name]), indicator: "green"});
                frappe.set_route("List", "Opportunity");
            }));
    });
}
