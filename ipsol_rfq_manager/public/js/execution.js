(function () {
  "use strict";
  const api = "ipsol_rfq_manager.execution.";
  const esc = value => frappe.utils.escape_html(String(value == null ? "" : value));
  const call = async (method, args) => (await frappe.call({method: api + method, args, freeze: true})).message;
  const link = (dt, name) => name ? `<a href="/app/${frappe.router.slug(dt)}/${encodeURIComponent(name)}">${esc(name)}</a>` : "";

  async function overview(frm) {
    if (frm.is_dirty()) return frappe.msgprint(__("Save this document first."));
    const args = {company: frm.doc.company, opportunity: frm.doctype === "Opportunity" ? frm.doc.name : undefined};
    const data = await call("overview", args);
    const d = new frappe.ui.Dialog({title: __("Shipment Execution"), size: "extra-large", fields: [{fieldname: "rows", fieldtype: "HTML"}]});
    const $box = d.fields_dict.rows.$wrapper;
    $box.html(`<p>${__("Overdue shipments")}: <strong>${esc(data.overdue)}</strong></p><p><button class="btn btn-default export" data-format="xlsx">${__("Excel")}</button> <button class="btn btn-default export" data-format="pdf">${__("PDF")}</button></p><div class="table-responsive"><table class="table table-bordered"><thead><tr>${["Shipment", "Stage", "Sales Order", "Purchase Order", "Inspection", "Deadline", "ETA", "Delivered"].map(t => `<th>${__(t)}</th>`).join("")}</tr></thead><tbody>${data.rows.map(r => `<tr><td>${link("IPSOL Shipment", r.name)}</td><td>${esc(r.status)}</td><td>${link("Sales Order", r.sales_order)}</td><td>${link("Purchase Order", r.purchase_order)}</td><td>${esc(r.inspection_status)}</td><td>${esc(r.expected_delivery)}</td><td>${esc(r.eta)}</td><td>${esc(r.actual_delivery)}</td></tr>`).join("") || `<tr><td colspan="8">${__("No shipments found.")}</td></tr>`}</tbody></table></div>${data.truncated ? `<p class="text-warning">${__("Only the first 500 records are shown. Narrow the company/opportunity filter before exporting.")}</p>` : ""}`);
    $box.find(".export").on("click", function () {
      const params = new URLSearchParams({...Object.fromEntries(Object.entries(args).filter(([, v]) => v)), format: this.dataset.format});
      window.open(`/api/method/${api}export_report?${params}`, "_blank", "noopener");
    });
    d.show();
  }
  for (const dt of ["Sales Order", "Purchase Order", "Opportunity"]) {
    frappe.ui.form.on(dt, {refresh(frm) {
      if (frm.is_new()) return;
      frm.add_custom_button(__("Shipment Execution"), () => overview(frm), __("IPSOL"));
      if (dt !== "Opportunity" && frm.doc.docstatus === 1) frm.add_custom_button(__("Plan Shipment"), () => {
        if (frm.is_dirty()) return frappe.msgprint(__("Save this document first."));
        frappe.confirm(__("Create a shipment plan for the unallocated order quantity? You can reduce the quantities for a partial shipment before proceeding."), async () => {
          const doc = await call("plan_shipment", {doctype: dt, name: frm.doc.name});
          frappe.set_route("Form", "IPSOL Shipment", doc.name);
        });
      }, __("IPSOL"));
    }});
  }
  frappe.ui.form.on("IPSOL Shipment", {refresh(frm) {
    frm.set_intro(__("Track manufacturing, inspection and shipment here. Quantities use stock UOM. Record actual receipts, deliveries and invoices in the linked ERPNext documents."), "blue");
    if (frm.is_new()) return;
    frm.add_custom_button(__("Current Delay Costs"), async () => {
      if (frm.is_dirty()) return frappe.msgprint(__("Save this document first."));
      const r = await call("shipment_metrics", {shipment: frm.doc.name});
      frappe.msgprint({title: __("Execution Metrics"), message: `<table class="table table-bordered">${[
        ["Delay Days", r.delay_days], ["Storage Days", r.storage_days], ["Estimated Penalty", `${frm.doc.currency} ${r.penalty_estimate}`],
        ["Estimated Demurrage", `${frm.doc.currency} ${r.demurrage_estimate}`], ["Accepted Quantity", r.accepted], ["Rejected Quantity", r.rejected]
      ].map(([label, value]) => `<tr><th>${__(label)}</th><td>${esc(value)}</td></tr>`).join("")}</table>`});
    }, __("IPSOL"));
    if (frm.doc.tracking_url && /^https?:\/\//i.test(frm.doc.tracking_url)) frm.add_custom_button(__("Carrier Tracking"), () => window.open(frm.doc.tracking_url, "_blank", "noopener"), __("IPSOL"));
  }});
})();
