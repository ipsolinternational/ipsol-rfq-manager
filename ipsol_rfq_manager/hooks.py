app_name = "ipsol_rfq_manager"
app_title = "IPSOL RFQ Manager"
app_publisher = "IPSOL"
app_description = "Procurement, conversations, confidential costing and trade operations for ERPNext"
app_email = "info@example.invalid"
app_license = "MIT"
required_apps = ["erpnext"]

override_doctype_class = {
    "Request for Quotation": "ipsol_rfq_manager.rfq.ManagedRFQ",
    "Email Queue": "ipsol_rfq_manager.throttle.ManagedEmailQueue",
}
override_whitelisted_methods = {
    "erpnext.buying.doctype.request_for_quotation.request_for_quotation.send_supplier_emails": "ipsol_rfq_manager.rfq.schedule_existing",
    "erpnext.crm.doctype.opportunity.opportunity.make_request_for_quotation": "ipsol_rfq_manager.opportunity_procurement.make_request_for_quotation",
}

before_migrate = "ipsol_rfq_manager.conversation_migration.prepare_legacy_read_flags"
after_install = "ipsol_rfq_manager.install.ensure_fields"
after_migrate = "ipsol_rfq_manager.install.ensure_fields"
extend_bootinfo = "ipsol_rfq_manager.boot.extend_bootinfo"

CONVERSATION_DOCTYPES = ("Lead", "Opportunity", "Quotation", "Sales Order", "Delivery Note", "Sales Invoice",
                         "Request for Quotation", "Supplier Quotation", "Purchase Order", "Purchase Receipt", "Purchase Invoice")
app_include_css = ["/assets/ipsol_rfq_manager/css/conversations.css"]
doctype_js = {dt: ["public/js/conversation_ui.js", "public/js/conversation_email_renderer.js", "public/js/conversation_composer.js", "public/js/conversation_reminders.js", "public/js/unified_conversations.js"] for dt in CONVERSATION_DOCTYPES}
# The existing RFQ interface remains available while the conversation cutover flag
# is off; supplier_conversations.js exits early when the new interface is enabled.
doctype_js["Request for Quotation"] += ["public/js/rfq.js", "public/js/supplier_conversations.js"]
for dt in ("Opportunity", "Request for Quotation", "Supplier Quotation", "Quotation", "Sales Order", "Purchase Order", "IPSOL Confidential Costing"):
    doctype_js.setdefault(dt, []).append("public/js/opportunity_procurement.js")
for dt in ("Lead", "Opportunity", "Quotation", "Sales Order", "Request for Quotation", "Supplier Quotation", "Purchase Order", "IPSOL Shipment"):
    doctype_js.setdefault(dt, []).append("public/js/sales_management.js")
for dt in ("Sales Order", "Purchase Order", "Opportunity", "IPSOL Shipment"):
    doctype_js.setdefault(dt, []).append("public/js/execution.js")
for dt in ("Quotation", "IPSOL Intercompany Deal"):
    doctype_js.setdefault(dt, []).append("public/js/intercompany.js")
doctype_js["Opportunity"].append("public/js/control_center.js")
for dt in ("IPSOL Supplier Price Intelligence", "Item"):
    doctype_js[dt] = ["public/js/price_history.js"]
for dt in ("IPSOL Supplier Intelligence", "Supplier"):
    doctype_js[dt] = ["public/js/intelligence.js"]
doctype_js["IPSOL Management Dashboard"] = ["public/js/management_dashboard.js"]
doctype_list_js = {dt: "public/js/conversation_list.js" for dt in CONVERSATION_DOCTYPES}

scheduler_events = {
    "cron": {
        "* * * * *": ["ipsol_rfq_manager.rfq.dispatch"],
        "*/30 * * * *": ["ipsol_rfq_manager.customer_counters.reconcile"],
    },
    "daily": ["ipsol_rfq_manager.daily_summary.send_daily", "ipsol_rfq_manager.automation.daily_tasks"],
}

doc_events = {dt: {
    "before_validate": "ipsol_rfq_manager.customer_counters.preserve_counters",
    "before_update_after_submit": "ipsol_rfq_manager.customer_counters.preserve_counters",
    "on_update": "ipsol_rfq_manager.customer_counters.document_changed",
} for dt in CONVERSATION_DOCTYPES}
doc_events["Supplier"] = {"validate": "ipsol_rfq_manager.classification.validate"}
doc_events["Communication"] = {
    "validate": "ipsol_rfq_manager.unified_conversations.stamp_company",
    "on_update": "ipsol_rfq_manager.customer_counters.communication_changed",
    "on_trash": "ipsol_rfq_manager.customer_counters.communication_changed",
}
doc_events["Request for Quotation"]["validate"] = "ipsol_rfq_manager.opportunity_procurement.validate_rfq_links"
doc_events["Supplier Quotation"].update({
    "validate": "ipsol_rfq_manager.opportunity_procurement.validate_supplier_offer",
    "before_save": "ipsol_rfq_manager.supplier_development.zero_draft_rates",
    "before_submit": "ipsol_rfq_manager.supplier_development.validate_price_entry",
})
doc_events["Quotation"].update({
    "validate": ["ipsol_rfq_manager.unified_conversations.sync_reference", "ipsol_rfq_manager.costing.validate_quotation"],
    "before_submit": "ipsol_rfq_manager.costing.validate_quotation_submission",
    "on_submit": "ipsol_rfq_manager.sales_management.quotation_submitted",
})
for dt in ("Sales Order", "Purchase Order"):
    doc_events[dt]["validate"] = ["ipsol_rfq_manager.order_integration.validate_unique_source", "ipsol_rfq_manager.intercompany.validate_order"]
for dt in ("Sales Order", "Delivery Note", "Sales Invoice"):
    existing = doc_events[dt].get("validate", [])
    doc_events[dt]["validate"] = ["ipsol_rfq_manager.unified_conversations.sync_reference"] + (existing if isinstance(existing, list) else [existing])
doc_events.update({
    "IPSOL Confidential Costing": {"validate": "ipsol_rfq_manager.costing.validate_costing"},
    "IPSOL Actual Cost": {"validate": "ipsol_rfq_manager.costing.validate_actual_cost", "on_trash": "ipsol_rfq_manager.costing.prevent_actual_cost_delete"},
    "IPSOL Sales Activity": {"validate": "ipsol_rfq_manager.sales_management.validate", "on_update": "ipsol_rfq_manager.sales_management.on_update"},
    "IPSOL Shipment": {"validate": "ipsol_rfq_manager.execution.validate"},
    "IPSOL Intercompany Deal": {"validate": "ipsol_rfq_manager.intercompany.validate"},
    "IPSOL Supplier Certificate": {"validate": "ipsol_rfq_manager.supplier_intelligence.validate_certificate"},
    "IPSOL Supplier Capability": {"validate": "ipsol_rfq_manager.supplier_intelligence.validate_capability"},
})
permission_query_conditions = {dt: "ipsol_rfq_manager." + module + ".permission_query_conditions" for dt, module in (
    ("IPSOL Sales Activity", "sales_management"), ("IPSOL Shipment", "execution"), ("IPSOL Intercompany Deal", "intercompany"))}
has_permission = {dt: "ipsol_rfq_manager." + module + ".has_permission" for dt, module in (
    ("IPSOL Sales Activity", "sales_management"), ("IPSOL Shipment", "execution"), ("IPSOL Intercompany Deal", "intercompany"))}
