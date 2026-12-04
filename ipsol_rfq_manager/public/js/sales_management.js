/* Internal sales and procurement activity workspace. No automatic email send. */
(function () {
  "use strict";
  const api = "ipsol_rfq_manager.sales_management.";
  const esc = value => frappe.utils.escape_html(String(value == null ? "" : value));
  const call = async (method, args, freeze = false) => (await frappe.call({method: api + method, args, freeze})).message;
  const link = (dt, name) => name ? `<a href="/app/${frappe.router.slug(dt)}/${encodeURIComponent(name)}">${esc(name)}</a>` : "";
  const editable = frm => !frm.is_new() && !frm.is_dirty();
  const requireSaved = frm => {
    if (!editable(frm)) { frappe.msgprint(__("Save your changes before opening this workspace.")); return false; }
    return true;
  };

  async function addActivity(frm, after) {
    const dialog = new frappe.ui.Dialog({title: __("Add Discussion or Follow Up"), fields: [
      {fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", reqd: 1, default: frm.doc.company},
      {fieldname: "activity_type", label: __("Activity"), fieldtype: "Select", reqd: 1,
        options: "Acknowledgement\nTechnical Clarification\nSupplier Negotiation\nCustomer Negotiation\nFollow Up\nCustomer Target\nCompetitor Offer\nOffer Submission\nAcceptance\nLost Reason\nSupplier Revision", default: "Follow Up"},
      {fieldname: "subject", label: __("Subject"), fieldtype: "Data", reqd: 1},
      {fieldname: "assigned_to", label: __("Assigned To"), fieldtype: "Link", options: "User", reqd: 1, default: frappe.session.user},
      {fieldname: "due_date", label: __("Due Date"), fieldtype: "Date", default: frappe.datetime.get_today()},
      {fieldname: "quotation", label: __("Customer Quotation"), fieldtype: "Link", options: "Quotation", default: frm.doctype === "Quotation" ? frm.doc.name : undefined},
      {fieldname: "party_type", label: __("Party Type"), fieldtype: "Select", options: "\nCustomer\nLead\nSupplier"},
      {fieldname: "party", label: __("Party"), fieldtype: "Dynamic Link", options: "party_type"},
      {fieldname: "description", label: __("Discussion / Action"), fieldtype: "Text Editor"},
      {fieldname: "currency", label: __("Currency"), fieldtype: "Link", options: "Currency", default: frm.doc.currency},
      {fieldname: "target_price", label: __("Customer Target Price"), fieldtype: "Currency", options: "currency"},
      {fieldname: "competitor", label: __("Competitor"), fieldtype: "Data"},
      {fieldname: "competitor_price", label: __("Competitor Price"), fieldtype: "Currency", options: "currency"},
      {fieldname: "negotiated_price", label: __("Negotiated Price"), fieldtype: "Currency", options: "currency"},
      {fieldname: "reason", label: __("Outcome / Lost Reason"), fieldtype: "Small Text"},
      {fieldname: "attachment", label: __("Supporting Document"), fieldtype: "Attach"}
    ], primary_action_label: __("Create Activity"), primary_action: async values => {
      dialog.get_primary_btn().prop("disabled", true);
      try {
        const result = await call("create_activity", {doctype: frm.doctype, name: frm.doc.name, values: JSON.stringify(values)}, true);
        dialog.hide();
        frappe.show_alert({message: __("Activity {0} created", [result.name]), indicator: "green"});
        if (after) after();
      } finally { dialog.get_primary_btn().prop("disabled", false); }
    }});
    dialog.show();
  }

  async function openWorkspace(frm) {
    if (!requireSaved(frm)) return;
    const d = new frappe.ui.Dialog({title: __("Sales and Procurement Activities"), size: "extra-large",
      fields: [{fieldname: "content", fieldtype: "HTML"}], primary_action_label: __("Add Activity"),
      primary_action: () => addActivity(frm, refresh)});
    const $box = d.fields_dict.content.$wrapper;
    let busy = false;
    async function refresh() {
      if (busy) return;
      busy = true;
      try {
        const data = await call("workspace", {doctype: frm.doctype, name: frm.doc.name});
        const activities = data.activities || [], offers = data.quotations || [];
        const candidates = (data.duplicates || {}).candidates || [];
        let html = `<div class="alert alert-info">${__("Follow-ups and commercial discussions stay linked to the opportunity. Completed activities keep their audit history.")}</div>`;
        if (candidates.length) html += `<div class="alert alert-warning">${__("Possible duplicate customer inquiries")}: ${candidates.map(r => link("Opportunity", r.name)).join(", ")}</div>`;
        html += `<h5>${__("Activities")}</h5><div class="table-responsive"><table class="table table-bordered"><thead><tr>${["Activity", "Subject", "Status", "Due", "Assigned To", "Document", "Action"].map(t => `<th>${__(t)}</th>`).join("")}</tr></thead><tbody>`;
        html += activities.map(r => `<tr><td>${esc(r.activity_type)}</td><td>${link("IPSOL Sales Activity", r.name)}<br>${esc(r.subject)}</td><td>${esc(r.status)}</td><td>${esc(r.due_date)}</td><td>${esc(r.assigned_to)}</td><td>${link(r.reference_doctype, r.reference_name)}</td><td>${r.status === "Open" ? `<button class="btn btn-xs btn-default ipsol-complete" data-name="${esc(r.name)}">${__("Complete")}</button>` : ""}</td></tr>`).join("") || `<tr><td colspan="7">${__("No activities yet.")}</td></tr>`;
        html += "</tbody></table></div>";
        html += `<h5>${__("Customer Offers and Revisions")}</h5><div class="table-responsive"><table class="table table-bordered"><thead><tr>${["Quotation", "Status", "Offer Stage", "Amount", "Valid Until", "Revision Of"].map(t => `<th>${__(t)}</th>`).join("")}</tr></thead><tbody>`;
        html += offers.map(r => `<tr><td>${link("Quotation", r.name)}</td><td>${esc(r.status)}</td><td>${esc(r.ipsol_offer_stage)}</td><td>${esc(r.currency)} ${esc(r.grand_total)}</td><td>${esc(r.valid_till)}</td><td>${link("Quotation", r.ipsol_revision_of)}</td></tr>`).join("") || `<tr><td colspan="6">${__("No offers yet.")}</td></tr>`;
        html += "</tbody></table></div>";
        const history = data.customer_history || {};
        if (history.customer) {
          html += `<h5>${__("Customer History")}</h5><p>${__("Payment Terms")}: ${esc(history.payment_terms || __("Not configured"))}</p>`;
          html += `<ul>${(history.orders || []).map(r => `<li>${link("Sales Order", r.name)} — ${esc(r.transaction_date)} — ${esc(r.currency)} ${esc(r.grand_total)} — ${esc(r.status)}</li>`).join("")}</ul>`;
        }
        $box.html(html);
        $box.find(".ipsol-complete").on("click", async function () {
          const button = $(this), name = button.attr("data-name");
          frappe.prompt([{fieldname: "reason", label: __("Outcome / Notes"), fieldtype: "Small Text"}], async values => {
            button.prop("disabled", true);
            try { await call("complete_activity", {name, reason: values.reason}, true); await refresh(); }
            finally { button.prop("disabled", false); }
          }, __("Complete Activity"), __("Complete"));
        });
      } finally { busy = false; }
    }
    d.show();
    await refresh();
  }

  for (const dt of ["Lead", "Opportunity", "Quotation", "Sales Order", "Request for Quotation", "Supplier Quotation", "Purchase Order", "IPSOL Shipment"]) {
    frappe.ui.form.on(dt, {refresh(frm) {
      if (frm.is_new()) return;
      frm.add_custom_button(__("Activities and Follow-ups"), () => openWorkspace(frm), __("IPSOL"));
      if (dt === "Opportunity") frm.add_custom_button(__("Draft Acknowledgement"), async () => {
        if (!requireSaved(frm)) return;
        const draft = await call("acknowledgement_draft", {opportunity: frm.doc.name});
        if (!window.ipsol_conversations || !window.ipsol_conversations.compose) {
          frappe.msgprint(__("Enable the app conversation interface and configure this company's outgoing account to compose the acknowledgement."));
          return;
        }
        window.ipsol_conversations.compose(frm, {subject: draft.subject, message: draft.message, recipients: draft.recipients});
      }, __("IPSOL"));
      if (dt === "Opportunity") frm.add_custom_button(__("Free Workflow Review"), async () => {
        if (!requireSaved(frm)) return;
        const data = (await frappe.call({method: "ipsol_rfq_manager.automation.suggest_actions", args: {opportunity: frm.doc.name}, freeze: true})).message;
        const dialog = new frappe.ui.Dialog({title: __("Recommended Review Actions"), size: "extra-large", fields: [{fieldname: "actions", fieldtype: "HTML"}]});
        dialog.fields_dict.actions.$wrapper.html(`<p>${esc(data.method)}</p><p>${__("Recommendations require your team's review. No quotation, order, or external email is submitted automatically.")}</p><div class="table-responsive"><table class="table table-bordered"><thead><tr>${["Review", "Document", "Reason", "Next Action"].map(t => `<th>${__(t)}</th>`).join("")}</tr></thead><tbody>${data.actions.map(r => `<tr><td>${esc(r.kind)}${r.item_code ? `<br>${esc(r.item_code)}` : ""}</td><td>${link(r.doctype, r.name)}</td><td>${esc(r.reason)}</td><td>${esc(r.action)}</td></tr>`).join("") || `<tr><td colspan="4">${__("No rule-based actions were found for the current data.")}</td></tr>`}</tbody></table></div>`);
        dialog.show();
      }, __("IPSOL"));
      if (["Opportunity", "Quotation", "Sales Order"].includes(dt)) frm.add_custom_button(__("Stock and Item Alternatives"), async () => {
        if (!requireSaved(frm)) return;
        const data = await call("item_options", {doctype: dt, name: frm.doc.name});
        const dialog = new frappe.ui.Dialog({title: __("Stock and Item Alternatives"), size: "extra-large", fields: [{fieldname: "options", fieldtype: "HTML"}]});
        dialog.fields_dict.options.$wrapper.html(`<p>${esc(data.note)}</p><h5>${__("Item Lead Times")}</h5><table class="table table-bordered"><thead><tr><th>${__("Item")}</th><th>${__("Stock UOM")}</th><th>${__("Master Lead Time (Days)")}</th></tr></thead><tbody>${data.items.map(r => `<tr><td>${link("Item", r.name)} ${esc(r.item_name)}</td><td>${esc(r.stock_uom)}</td><td>${esc(r.lead_time_days)}</td></tr>`).join("")}</tbody></table><h5>${__("Warehouse Availability")}</h5>${data.stock_access ? `<table class="table table-bordered"><thead><tr>${["Item", "Warehouse", "Actual", "Reserved", "Ordered", "Projected"].map(t => `<th>${__(t)}</th>`).join("")}</tr></thead><tbody>${data.stock.map(r => `<tr><td>${esc(r.item_code)}</td><td>${esc(r.warehouse)}</td><td>${esc(r.actual_qty)}</td><td>${esc(r.reserved_qty)}</td><td>${esc(r.ordered_qty)}</td><td>${esc(r.projected_qty)}</td></tr>`).join("")}</tbody></table>` : `<p>${__("Stock read permission is required to display availability.")}</p>`}<h5>${__("Configured Alternatives")}</h5><ul>${data.alternatives.map(r => `<li>${esc(r.item_code)} → ${link("Item", r.alternative_item_code)}</li>`).join("") || `<li>${__("No accessible alternatives are configured.")}</li>`}</ul>`);
        dialog.show();
      }, __("IPSOL"));
      if (dt === "Quotation" && frm.doc.docstatus !== 2) frm.add_custom_button(__("Create Offer Revision"), () => {
        if (!requireSaved(frm)) return;
        if (frm.doc.ipsol_costing) {
          if (window.ipsol && ipsol.procurement && ipsol.procurement.open) return ipsol.procurement.open(frm);
          return frappe.msgprint(__("Open Procurement → Compare, Cost and Create Offer to create a protected costing revision."));
        }
        frappe.prompt([{fieldname: "reason", label: __("Revision Reason"), fieldtype: "Small Text", reqd: 1}], async values => {
          const doc = await call("revise_quotation", {quotation: frm.doc.name, reason: values.reason}, true);
          frappe.set_route("Form", "Quotation", doc.name);
        }, __("Create Alternative Offer"), __("Create Draft"));
      }, __("IPSOL"));
    }});
  }
})();
