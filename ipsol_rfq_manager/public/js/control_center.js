(function () {
  if (window.ipsol_control_center_loaded) return;
  window.ipsol_control_center_loaded = true;
  const api = "ipsol_rfq_manager.control_center.";
  const e = value => frappe.utils.escape_html(String(value ?? ""));
  const documentLink = (dt, name) => `<a href="/app/${frappe.router.slug(dt)}/${encodeURIComponent(name)}">${e(name)}</a>`;
  frappe.ui.form.on("Opportunity", {refresh(frm) {
    if (frm.is_new()) return;
    frm.add_custom_button(__("Control Center"), async () => {
      if (frm.is_dirty()) {frappe.msgprint(__("Save the Opportunity before opening the Control Center.")); return;}
      const d = new frappe.ui.Dialog({title: __("Opportunity Control Center"), size: "extra-large", fields: [{fieldname: "view", fieldtype: "HTML"}]});
      let busy = false;
      async function refresh() {
        if (busy) return; busy = true;
        try {
          const {message: v} = await frappe.call({method: api + "overview", args: {opportunity: frm.doc.name}});
          const h = d.fields_dict.view.$wrapper;
          const section = (title, dt, rows) => `<h5>${__(title)}</h5><p>${rows.map(row => `${documentLink(dt, row.name)} <span class="text-muted">${e(row.status || (row.docstatus ? "Submitted" : "Draft"))}${row.grand_total == null ? "" : " · " + e(row.currency) + " " + e(row.grand_total)}</span>`).join("<br>") || __("None")}</p>`;
          h.html(`<h4>${e(v.opportunity)} · ${e(v.status)}</h4><p>${e(v.company)}</p>
            <p><b>${e(v.inquiry_items)}</b> ${__("inquiry lines")} · <b>${e(v.rfqs.length)}</b> ${__("RFQs")} · <b>${e(v.offers.length)}</b> ${__("supplier offers")}</p>
            <p><button class="btn btn-primary btn-sm" data-action="compare">${__("Compare and Create Offer")}</button> <button class="btn btn-default btn-sm" data-action="refresh">${__("Refresh")}</button></p>
            ${!v.procurement_available ? `<p>${__("Supplier details require procurement read permissions.")}</p>` : ""}
            ${v.unmapped_offers ? `<p class="text-warning">${e(v.unmapped_offers)} ${__("offer lines need an Opportunity line mapping.")}</p>` : ""}
            <table class="table table-bordered"><thead><tr><th>${__("Item")}</th><th>${__("Requested")}</th><th>${__("Suppliers")}</th><th>${__("Compliant")}</th><th>${__("Coverage")}</th></tr></thead><tbody>
            ${v.coverage.map(r => `<tr><td>${e(r.item_code)}</td><td>${e(r.requested_qty)} ${e(r.uom)}</td><td>${e(r.suppliers)}</td><td>${e(r.compliant)}</td><td>${e(r.coverage)}</td></tr>`).join("")}</tbody></table>
            <h5>${__("RFQs")}</h5><p>${v.rfqs.map(name => documentLink("Request for Quotation", name)).join(" · ") || __("None")}</p>
            ${section("Supplier Offers", "Supplier Quotation", v.offers)}
            <h5>${__("Customer Quotations")}</h5><div data-quotations></div>
            ${section("Confidential Costings", "IPSOL Confidential Costing", v.costings)}
            ${section("Sales Orders", "Sales Order", v.sales_orders)}${section("Purchase Orders", "Purchase Order", v.purchase_orders)}
            ${section("Shipment Tracking", "IPSOL Shipment", v.shipments)}${section("Follow Up and Decisions", "IPSOL Sales Activity", v.activities)}
            ${section("Intercompany Deals", "IPSOL Intercompany Deal", v.intercompany)}`);
          h.find('[data-action="refresh"]').on("click", refresh);
          h.find('[data-action="compare"]').prop("disabled", !v.procurement_available).on("click", () => {
            d.hide();
            if (window.ipsol?.procurement?.open) ipsol.procurement.open(frm);
            else frm.custom_buttons?.[__("Compare and Create Quotation")]?.trigger("click");
          });
          const qarea = h.find("[data-quotations]");
          if (!v.quotations.length) qarea.text(__("No customer quotation yet."));
          for (const q of v.quotations) {
            const row = $('<div class="mb-3">').appendTo(qarea);
            row.append(`${documentLink("Quotation", q.name)} · ${e(q.status)} · ${e(q.currency)} ${e(q.grand_total)} `);
            for (const action of q.actions) {
              $('<button class="btn btn-default btn-sm ml-2">').text(__(action.label)).appendTo(row).on("click", () => frappe.confirm(__("Apply {0} to {1}? Review the quotation and its customer print before confirming.", [action.label, q.name]), async () => {
                row.find("button").prop("disabled", true);
                try {await frappe.call({method: api + "submit_quotation", args: {opportunity: frm.doc.name, quotation: q.name, action: action.action, expected_modified: q.modified}, freeze: true}); await refresh();}
                finally {row.find("button").prop("disabled", false);}
              }));
            }
            if (q.docstatus === 1 && q.can_email) $('<button class="btn btn-primary btn-sm ml-2">').text(__("Prepare Customer Email")).appendTo(row).on("click", async () => {
              await frappe.call({method: api + "quotation_email_context", args: {opportunity: frm.doc.name, quotation: q.name}});
              // Open the submitted quotation so native print, email permissions,
              // account routing and the quotation's own thread remain authoritative.
              d.hide(); await frappe.set_route("Form", "Quotation", q.name);
              if (window.ipsol_conversations?.compose) await ipsol_conversations.compose(cur_frm, {mode: "new", attach_document_print: true});
              else cur_frm.timeline.compose_mail();
            });
          }
        } finally {busy = false;}
      }
      d.show(); await refresh();
    }, __("Procurement"));
  }});
})();
