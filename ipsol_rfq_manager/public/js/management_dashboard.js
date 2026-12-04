(function () {
  if (window.ipsol_management_dashboard_loaded) return;
  window.ipsol_management_dashboard_loaded = true;
  const api = "ipsol_rfq_manager.management_dashboard.";
  const e = value => frappe.utils.escape_html(String(value ?? ""));
  frappe.ui.form.on("IPSOL Management Dashboard", {refresh(frm) {
    frm.disable_save();
    if (frappe.user_roles.includes("System Manager")) frm.add_custom_button(__("Deployment Check"), async () => {
      const {message: data} = await frappe.call({method: "ipsol_rfq_manager.release_checks.check", freeze: true});
      const check = new frappe.ui.Dialog({title: __("Deployment Check"), size: "extra-large", fields: [{fieldname: "checks", fieldtype: "HTML"}]});
      check.fields_dict.checks.$wrapper.html(`<p>${__("App version")}: ${e(data.app_version)} · Python ${e(data.python_version)}</p>
        <p>${e(data.note)}</p><table class="table table-bordered"><tr><th>${__("Check")}</th><th>${__("Result")}</th><th>${__("Details")}</th></tr>
        ${data.checks.map(r => `<tr><td>${e(r.check)}</td><td>${r.passed ? __("Pass") : __("Review")}</td><td>${e(r.detail)}</td></tr>`).join("")}</table>
        <h5>${__("Site Settings")}</h5><p>${Object.entries(data.flags).map(([key, value]) => `${e(key)} = ${e(value)}`).join("<br>")}</p>
        <h5>${__("Enabled Client Scripts to Review")}</h5><ul>${data.enabled_client_scripts.map(s => `<li>${e(s.name)} · ${e(s.dt)} · ${e(s.view)}</li>`).join("") || `<li>${__("None")}</li>`}</ul>
        <h5>${__("Outgoing Account Company Mapping")}</h5><ul>${data.outgoing_accounts.map(a => `<li>${e(a.email_id)} → ${e(a.ipsol_company || __("Company mapping required"))}</li>`).join("")}</ul>
        <h5>${__("Enabled Server Scripts to Review")}</h5><p>${__("Server Scripts enabled in site configuration")}: ${data.server_scripts_enabled ? __("Yes") : __("No")}</p>
        <ul>${data.enabled_server_scripts.map(s => `<li>${e(s.name)} · ${e(s.script_type)} · ${e(s.reference_doctype || s.api_method)}</li>`).join("") || `<li>${__("None")}</li>`}</ul>`);
      check.show();
    });
    const wrapper = frm.fields_dict.dashboard.$wrapper;
    wrapper.html(`<h3>${__("Management Dashboard")}</h3><p>${__("Review opportunities, procurement, sales and execution using your document and company permissions.")}</p><button class="btn btn-primary">${__("Open Dashboard")}</button>`).find("button").on("click", () => {
      let busy = false;
      const d = new frappe.ui.Dialog({title: __("Management Dashboard"), size: "extra-large", fields: [
        ...[["company", "Company"], ["employee", "Employee"], ["customer", "Customer"], ["supplier", "Supplier"], ["item_group", "Item Group"]].map(([fieldname, options]) => ({fieldname, label: __(options), fieldtype: "Link", options})),
        {fieldname: "from_date", label: __("From Date"), fieldtype: "Date"}, {fieldname: "to_date", label: __("To Date"), fieldtype: "Date"},
        {fieldname: "results", fieldtype: "HTML"}
      ], primary_action_label: __("Refresh Dashboard"), async primary_action(filters) {
        if (busy) return; busy = true; d.get_primary_btn().prop("disabled", true);
        try {
          const {message: data} = await frappe.call({method: api + "overview", args: {filters: JSON.stringify(filters)}});
          const h = d.fields_dict.results.$wrapper;
          h.html(`<p>${e(data.note)}</p><div style="display:flex;flex-wrap:wrap;gap:12px">${Object.entries(data.counts).map(([dt, value]) => `<div class="border rounded p-3"><b>${e(dt)}</b><h3>${e(value.total)}</h3>${e(value.draft)} ${__("draft")}</div>`).join("")}</div>
          <p><button class="btn btn-default btn-sm" data-format="xlsx">${__("Excel")}</button> <button class="btn btn-default btn-sm" data-format="pdf">${__("PDF")}</button></p>
          <div style="overflow:auto"><table class="table table-bordered"><thead><tr><th>${__("Document")}</th><th>${__("Company")}</th><th>${__("Customer / Supplier")}</th><th>${__("Date / Owner")}</th><th>${__("Status")}</th><th>${__("Total")}</th></tr></thead><tbody>${data.records.map(r => `<tr><td>${e(r.doctype)}<br><a href="/app/${frappe.router.slug(r.doctype)}/${encodeURIComponent(r.name)}">${e(r.name)}</a></td><td>${e(r.company)}</td><td>${e(r.party)}</td><td>${e(r.date)}<br>${e(r.owner)}</td><td>${e(r.status)}</td><td>${r.amount == null ? "—" : e(r.amount) + " " + e(r.currency)}</td></tr>`).join("") || `<tr><td colspan="6">${__("No records match these filters")}</td></tr>`}</tbody></table></div>`);
          h.find("[data-format]").on("click", function () {window.open("/api/method/" + api + "export?" + new URLSearchParams({filters: JSON.stringify(filters), format: this.dataset.format}).toString(), "_blank", "noopener");});
        } finally {busy = false; d.get_primary_btn().prop("disabled", false);}
      }}); d.show();
    });
  }});
})();
