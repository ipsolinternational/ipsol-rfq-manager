(function () {
  if (window.ipsol_intelligence_loaded) return;
  window.ipsol_intelligence_loaded = true;
  const api = "ipsol_rfq_manager.supplier_intelligence.";
  const e = value => frappe.utils.escape_html(String(value ?? ""));
  function scorecard(supplier) {
    let busy = false;
    const d = new frappe.ui.Dialog({title: __("Supplier Intelligence"), size: "extra-large", fields: [
      {fieldname: "supplier", label: __("Supplier"), fieldtype: "Link", options: "Supplier", reqd: 1, default: supplier},
      {fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company"},
      {fieldname: "from_date", label: __("From Date"), fieldtype: "Date"},
      {fieldname: "to_date", label: __("To Date"), fieldtype: "Date"},
      {fieldname: "results", fieldtype: "HTML"}
    ], primary_action_label: __("Review Scorecard"), async primary_action(args) {
      if (busy) return; busy = true; d.get_primary_btn().prop("disabled", true);
      try {
        const {message: data} = await frappe.call({method: api + "scorecard", args});
        const h = d.fields_dict.results.$wrapper;
        h.html(`<h4>${e(data.supplier)} · ${e(data.verification)}</h4><p>${__("Evidence score")}: <b>${e(data.rating.score ?? "—")}/100</b> · ${__("Evidence coverage")}: ${e(data.rating.evidence_coverage_percent)}%</p>
        <p class="text-muted">${__("Recommendations need review. Missing evidence is excluded from the score.")} ${e(data.quality_method)}</p>
        <table class="table table-bordered"><tbody>${Object.entries(data.metrics).map(([key, value]) => `<tr><th>${e(key.replaceAll("_", " "))}</th><td>${value == null ? __("No evidence") : e(value) + "%"}</td></tr>`).join("")}</tbody></table>
        <p>${Object.entries(data.samples).map(([key, value]) => `${e(key.replaceAll("_", " "))}: <b>${e(value)}</b>`).join(" · ")}</p>
        <p>${__("Average quote response")}: ${e(data.average_quote_response_days ?? "—")} ${__("days")}</p>
        <p>${e(data.email_health.note)} ${__("Preparation failures")}: ${e(data.email_health.failed_preparations)}</p>
        <h5>${__("Expiring / Expired Certificates")}</h5><ul>${data.certificates.map(c => `<li><a href="/app/ipsol-supplier-certificate/${encodeURIComponent(c.name)}">${e(c.certificate_type)}</a> · ${e(c.expires_on)} · ${e(c.verification_status)}</li>`).join("") || `<li>${__("None in the next 30 days")}</li>`}</ul>
        <button class="btn btn-default btn-sm" data-format="xlsx">${__("Excel")}</button> <button class="btn btn-default btn-sm" data-format="pdf">${__("PDF")}</button>`);
        h.find("[data-format]").on("click", function () {window.open("/api/method/" + api + "export_scorecard?" + new URLSearchParams({...args, format: this.dataset.format}).toString(), "_blank", "noopener");});
      } finally {busy = false; d.get_primary_btn().prop("disabled", false);}
    }}); d.show();
  }
  function recommend() {
    const d = new frappe.ui.Dialog({title: __("Find Capable Suppliers"), size: "large", fields: [
      {fieldname: "item_codes", label: __("Items"), fieldtype: "MultiSelectList", reqd: 1, get_data: txt => frappe.db.get_link_options("Item", txt)},
      {fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company"},
      {fieldname: "results", fieldtype: "HTML"}
    ], primary_action_label: __("Find Suppliers"), async primary_action(args) {
      d.get_primary_btn().prop("disabled", true);
      try {
        const {message: rows} = await frappe.call({method: api + "recommend", args: {...args, item_codes: JSON.stringify(args.item_codes)}});
        d.fields_dict.results.$wrapper.html(`<p>${__("Ranked by selected item coverage, then management rating. Confirm specifications, approvals, price and delivery before selection.")}</p><table class="table table-bordered"><tr><th>${__("Supplier")}</th><th>${__("Coverage")}</th><th>${__("Rating")}</th><th>${__("Evidence")}</th></tr>${rows.map(r => `<tr><td><a href="/app/supplier/${encodeURIComponent(r.name)}">${e(r.name)}</a></td><td>${e(r.coverage_percent)}%</td><td>${e(r.custom_supplier_rating)}/5</td><td>${e(r.evidence)}<br>${e(r.covered_items.join(", "))}</td></tr>`).join("")}</table>`);
      } finally {d.get_primary_btn().prop("disabled", false);}
    }}); d.show();
  }
  frappe.provide("ipsol.intelligence"); ipsol.intelligence.scorecard = scorecard;
  frappe.ui.form.on("Supplier", {refresh(frm) {if (!frm.is_new()) {
    frm.add_custom_button(__("Supplier Scorecard"), () => scorecard(frm.doc.name), __("Intelligence"));
    frm.add_custom_button(__("Certificates"), () => frappe.set_route("List", "IPSOL Supplier Certificate", {supplier: frm.doc.name}), __("Intelligence"));
    frm.add_custom_button(__("Product Capabilities"), () => frappe.set_route("List", "IPSOL Supplier Capability", {supplier: frm.doc.name}), __("Intelligence"));
  }}});
  frappe.ui.form.on("IPSOL Supplier Intelligence", {refresh(frm) {
    frm.disable_save(); frm.fields_dict.dashboard.$wrapper.html(`<h3>${__("Supplier Intelligence")}</h3><p>${__("Use quotation and purchase history, technical reviews, deliveries and certificate evidence to review supplier suitability.")}</p><button class="btn btn-primary" data-action="score">${__("Supplier Scorecard")}</button> <button class="btn btn-default" data-action="recommend">${__("Find Capable Suppliers")}</button> <button class="btn btn-default" data-action="certificates">${__("Certificates")}</button>`).find("button").on("click", function () {
      if (this.dataset.action === "score") scorecard(); else if (this.dataset.action === "recommend") recommend(); else frappe.set_route("List", "IPSOL Supplier Certificate");
    });
  }});
})();
