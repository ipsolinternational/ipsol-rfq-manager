app_name = "ipsol_rfq_manager"
app_title = "IPSOL RFQ Manager"
app_publisher = "IPSOL"
app_description = "Bulk supplier selection and controlled email dispatch"
app_email = "info@example.invalid"
app_license = "MIT"
required_apps = ["erpnext"]
override_doctype_class = {
    "Request for Quotation": "ipsol_rfq_manager.rfq.ManagedRFQ",
    "Email Queue": "ipsol_rfq_manager.throttle.ManagedEmailQueue",
}
override_whitelisted_methods = {
    "erpnext.buying.doctype.request_for_quotation.request_for_quotation.send_supplier_emails":
        "ipsol_rfq_manager.rfq.schedule_existing"
}
doctype_js = {"Request for Quotation": ["public/js/rfq.js", "public/js/supplier_conversations.js"]}
after_install = "ipsol_rfq_manager.install.ensure_fields"
after_migrate = "ipsol_rfq_manager.install.ensure_fields"
scheduler_events = {"cron": {"* * * * *": ["ipsol_rfq_manager.rfq.dispatch"]}}

doc_events = {"Supplier": {"validate": "ipsol_rfq_manager.classification.validate"}}

doctype_js["Opportunity"] = "public/js/opportunity_procurement.js"

doctype_js["Opportunity"] = ["public/js/opportunity_procurement.js", "public/js/customer_preview.js"]
doctype_js["Quotation"] = "public/js/customer_preview.js"
doctype_js["IPSOL Confidential Costing"] = "public/js/customer_preview.js"

doc_events["Communication"] = {"on_update": "ipsol_rfq_manager.customer_counters.communication_changed"}

scheduler_events["cron"]["*/30 * * * *"] = ["ipsol_rfq_manager.customer_counters.reconcile"]

scheduler_events["daily"] = ["ipsol_rfq_manager.daily_summary.send_daily"]

for _order_dt in ("Sales Order", "Purchase Order"):
    doc_events.setdefault(_order_dt, {})["validate"] = "ipsol_rfq_manager.order_integration.validate_unique_source"

doctype_js["IPSOL Supplier Price Intelligence"] = "public/js/price_history.js"

extend_bootinfo = "ipsol_rfq_manager.boot.extend_bootinfo"
for _customer_dt in ("Opportunity", "Quotation"):
    _scripts = doctype_js[_customer_dt]
    doctype_js[_customer_dt] = ([_scripts] if isinstance(_scripts, str) else _scripts) + ["public/js/customer_conversations_legacy.js"]

for _conversation_dt in ("Lead", "Sales Order", "Delivery Note", "Sales Invoice", "Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice"):
    doctype_js[_conversation_dt] = "public/js/document_conversations.js"

doctype_js["Opportunity"].append("public/js/control_center.js")
