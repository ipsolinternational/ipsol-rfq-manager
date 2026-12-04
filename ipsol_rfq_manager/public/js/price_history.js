(function () {
  if (window.ipsol_price_history_loaded) return;
  window.ipsol_price_history_loaded = true;
  const method = "ipsol_rfq_manager.price_history.";
  const esc = value => frappe.utils.escape_html(String(value ?? ""));
  const link = row => `<a href="/app/${frappe.router.slug(row.source_type)}/${encodeURIComponent(row.name)}">${esc(row.name)}</a>`;
  const fields = [
    {fieldname: "items", label: __("Items"), fieldtype: "MultiSelectList", reqd: 1,
      get_data: txt => frappe.db.get_link_options("Item", txt)},
    {fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company"},
    {fieldname: "supplier", label: __("Supplier"), fieldtype: "Link", options: "Supplier"},
    {fieldname: "source_type", label: __("Sources"), fieldtype: "Select", options: ["Both", "Supplier Quotation", "Purchase Order"], default: "Both"},
    {fieldname: "from_date", label: __("From Date"), fieldtype: "Date"},
    {fieldname: "to_date", label: __("To Date"), fieldtype: "Date"},
    {fieldname: "deviation_threshold", label: __("Deviation Alert (%)"), fieldtype: "Float", default: 30},
    {fieldname: "results", fieldtype: "HTML"}
  ];
  function open(initial) {
    let busy = false;
    const d = new frappe.ui.Dialog({title: __("Supplier Price Intelligence"), size: "extra-large", fields,
      primary_action_label: __("Analyze Prices"), async primary_action(values) {
        if (busy) return;
        busy = true; d.get_primary_btn().prop("disabled", true);
        try {
          const args = {...values, items: JSON.stringify(values.items)}; delete args.results;
          const {message: data} = await frappe.call({method: method + "analyze", args});
          const h = d.fields_dict.results.$wrapper;
          h.html(`<p>${esc(data.method)}</p><p class="text-muted">${esc(data.note)}</p>
            <p><button class="btn btn-default btn-sm" data-export="xlsx">${__("Excel")}</button>
            <button class="btn btn-default btn-sm" data-export="pdf">${__("PDF")}</button></p>
            <h5>${__("Price Trends")}</h5><div style="overflow:auto"><table class="table table-bordered"><thead><tr>
            <th>${__("Item / Source")}</th><th>${__("Company")}</th><th>${__("Samples")}</th><th>${__("Latest / Stock UOM")}</th><th>${__("Earlier Median")}</th><th>${__("Change")}</th></tr></thead><tbody>
            ${data.trends.map(r => `<tr class="${r.clarification_required ? "text-danger" : ""}"><td>${esc(r.item_code)}<br>${esc(r.source_type)}</td><td>${esc(r.company)}</td><td>${esc(r.samples)}</td><td>${esc(r.latest_rate)} ${esc(r.currency)} / ${esc(r.stock_uom)}</td><td>${esc(r.previous_median ?? "—")}</td><td>${r.deviation_percent == null ? "—" : esc(r.deviation_percent) + "%"}${r.clarification_required ? " · " + __("Clarify") : ""}</td></tr>`).join("") || `<tr><td colspan="6">${__("No comparable historical evidence")}</td></tr>`}</tbody></table></div>
            <h5>${__("Document History")}</h5><div style="overflow:auto"><table class="table table-bordered"><thead><tr><th>${__("Item")}</th><th>${__("Document / Date")}</th><th>${__("Supplier / Company")}</th><th>${__("Qty / UOM")}</th><th>${__("Unit Rate")}</th><th>${__("Net Stock Rate")}</th><th>${__("Trade Terms")}</th></tr></thead><tbody>
            ${data.rows.map(r => `<tr><td>${esc(r.item_code)}</td><td>${link(r)}<br>${esc(r.transaction_date)}</td><td>${esc(r.supplier)}<br>${esc(r.company)}</td><td>${esc(r.qty)} ${esc(r.uom)}</td><td>${esc(r.rate)} ${esc(r.currency)}</td><td>${esc(r.base_stock_rate ?? "—")} ${esc(r.base_currency)} / ${esc(r.stock_uom)}</td><td>${esc(r.incoterm)} ${esc(r.named_place)}</td></tr>`).join("") || `<tr><td colspan="7">${__("No submitted records match")}</td></tr>`}</tbody></table></div>`);
          h.find("[data-export]").on("click", function () {
            const query = {...args, format: this.dataset.export}; delete query.deviation_threshold;
            window.open("/api/method/" + method + "export?" + new URLSearchParams(query).toString(), "_blank", "noopener");
          });
        } finally {busy = false; d.get_primary_btn().prop("disabled", false);}
      }});
    d.show(); if (initial?.length) d.set_value("items", initial);
  }
  frappe.provide("ipsol.price_intelligence"); ipsol.price_intelligence.open = open;
  frappe.ui.form.on("IPSOL Supplier Price Intelligence", {refresh(frm) {
    frm.disable_save();
    frm.fields_dict.instructions.$wrapper.html(`<p>${__("Compare submitted supplier quotations and purchase prices across items, dates and suppliers. Historical exchange rates and stock units are shown explicitly.")}</p><button class="btn btn-primary">${__("Analyze Supplier Prices")}</button>`).find("button").on("click", () => open());
  }});
  frappe.ui.form.on("Item", {refresh(frm) {if (!frm.is_new()) frm.add_custom_button(__("Supplier Price History"), () => open([frm.doc.name]), __("Procurement"));}});
})();
