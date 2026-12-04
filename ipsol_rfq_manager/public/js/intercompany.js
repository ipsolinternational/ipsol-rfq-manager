(function () {
  "use strict";
  const api = "ipsol_rfq_manager.intercompany.";
  const esc = value => frappe.utils.escape_html(String(value == null ? "" : value));
  const call = async (method, args) => (await frappe.call({method: api + method, args, freeze: true})).message;
  frappe.ui.form.on("Quotation", {refresh(frm) {
    if (frm.is_new() || frm.doc.docstatus === 2 || frm.doc.quotation_to !== "Customer") return;
    frm.add_custom_button(__("Intercompany Deal"), () => {
      if (frm.is_dirty()) return frappe.msgprint(__("Save this document first."));
      frappe.new_doc("IPSOL Intercompany Deal", {source_quotation: frm.doc.name, selling_company: frm.doc.company,
        internal_customer: frm.doc.party_name, selling_currency: frm.doc.currency, buying_currency: frm.doc.currency,
        transfer_exchange_rate: 1});
    }, __("IPSOL"));
  }});
  frappe.ui.form.on("IPSOL Intercompany Deal", {refresh(frm) {
    frm.set_intro(__("Use an internal customer and supplier representing the two legal companies. Review and submit each native order in its own company. Reporting FX does not change the shared transaction currency."), "blue");
    if (frm.is_new()) return;
    function prepare(kind) {
      if (frm.is_dirty()) return frappe.msgprint(__("Save this deal first."));
      const field = kind === "sales" ? "delivery_date" : "schedule_date";
      frappe.prompt([{fieldname: field, label: kind === "sales" ? __("Delivery Date") : __("Required By"), fieldtype: "Date", reqd: 1, default: frappe.datetime.add_days(frappe.datetime.get_today(), 7)}], async values => {
        const doc = await call(`prepare_${kind}_order`, {deal: frm.doc.name, ...values});
        frappe.set_route("Form", doc.doctype, doc.name);
      }, __("Prepare Draft Order"), __("Create Draft"));
    }
    if (!frm.doc.sales_order && !["Completed", "Cancelled"].includes(frm.doc.status)) frm.add_custom_button(__("Prepare Selling Sales Order"), () => prepare("sales"), __("Create"));
    if (frm.doc.sales_order && !frm.doc.purchase_order && !["Completed", "Cancelled"].includes(frm.doc.status)) frm.add_custom_button(__("Prepare Buying Purchase Order"), () => prepare("purchase"), __("Create"));
    for (const [field, dt] of [["sales_order", "Sales Order"], ["purchase_order", "Purchase Order"], ["source_quotation", "Quotation"]]) {
      if (frm.doc[field]) frm.add_custom_button(__(dt), () => frappe.set_route("Form", dt, frm.doc[field]), __("View"));
    }
    frm.add_custom_button(__("Intercompany Report"), async () => {
      const data = await call("report", {});
      const d = new frappe.ui.Dialog({title: __("Intercompany Trading"), size: "extra-large", fields: [{fieldname: "report", fieldtype: "HTML"}]});
      d.fields_dict.report.$wrapper.html(`<p>${esc(data.note)}</p><p><button class="btn btn-default ipsol-export" data-format="xlsx">${__("Excel")}</button> <button class="btn btn-default ipsol-export" data-format="pdf">${__("PDF")}</button></p><div class="table-responsive"><table class="table table-bordered"><thead><tr>${["Deal", "Selling Company", "Buying Company", "Status", "Seller Estimated Profit", "Buyer Estimated Profit"].map(t => `<th>${__(t)}</th>`).join("")}</tr></thead><tbody>${data.rows.map(r => `<tr><td><a href="/app/ipsol-intercompany-deal/${encodeURIComponent(r.name)}">${esc(r.name)}</a></td><td>${esc(r.selling_company)}</td><td>${esc(r.buying_company)}</td><td>${esc(r.status)}</td><td>${esc(r.selling_currency)} ${esc(r.selling_estimated_profit)}</td><td>${esc(r.buying_currency)} ${r.buying_estimated_profit == null ? __("No customer offer linked") : esc(r.buying_estimated_profit)}</td></tr>`).join("")}</tbody></table></div>`);
      d.fields_dict.report.$wrapper.find(".ipsol-export").on("click", function () {window.open(`/api/method/${api}export_report?format=${this.dataset.format}`, "_blank", "noopener");});
      d.show();
    }, __("View"));
  }});
})();
