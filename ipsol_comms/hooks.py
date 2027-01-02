app_name = "ipsol_comms"
app_title = "IPSOL Communications"
app_publisher = "IPSOL International"
app_description = "Company-aware CRM/RFQ email conversations, supplier invitations, reminders and manager dashboard"
app_email = ""
app_license = "MIT"
from ipsol_comms import __version__ as app_version  # one version for assets and the app
required_apps = ["erpnext"]

# Never overwrite a standard DocType implementation; extend the RFQ method needed
# to suppress ERPNext's supplier-portal/user creation path.
extend_doctype_class = {
    "Request for Quotation": ["ipsol_comms.rfq_extension.EmailOnlyRFQMixin"]
}

_CASE = "ipsol_comms.services.cases"
_QTN = "ipsol_comms.services.quotation"
_ORD = "ipsol_comms.services.orders"
_case_events = {"on_submit": f"{_CASE}.on_document_event", "on_cancel": f"{_CASE}.on_document_event"}
_case_filled = dict(_case_events, validate=f"{_CASE}.fill_trade_file")

_PARTY_ACC = "ipsol_comms.services.accounting.set_party_account"
doc_events = {
    # case-history links never block deleting a cancelled document
    "*": {"on_trash": "ipsol_comms.services.cases.drop_history_links"},
    "Communication": {
        "after_insert": ["ipsol_comms.services.matching.capture_creation_email",
                         "ipsol_comms.services.project_conversations.on_communication",
                         "ipsol_comms.services.po_conversations.on_communication",
                         "ipsol_comms.services.outreach.on_communication",
                         "ipsol_comms.services.marketing.on_communication"],
        "on_update": "ipsol_comms.services.matching.on_communication_change"
    },
    "Opportunity": {
        "before_insert": "ipsol_comms.services.intake.set_company_from_mailbox",
        "before_validate": f"{_CASE}.protect_case_fields",
        "after_insert": ["ipsol_comms.services.matching.remember_new_opportunity",
                         f"{_CASE}.on_opportunity_insert",
                         "ipsol_comms.services.marketing.on_opportunity_insert"],
        "on_trash": "ipsol_comms.services.opportunity_cleanup.on_trash",
        "on_update": ["ipsol_comms.services.matching.on_opportunity_change",
                      f"{_CASE}.on_opportunity_update"],
    },
    "Request for Quotation": {
        "before_validate": ["ipsol_comms.services.item_units.fix_units",
                            "ipsol_comms.services.landed_cost.route_rfq", "ipsol_comms.services.descriptions.tidy_descriptions"],
        "validate": ["ipsol_comms.services.dispatch.set_company_sender", "ipsol_comms.services.dispatch.one_rfq_per_supplier",
                     f"{_CASE}.fill_trade_file"],
        "on_update": "ipsol_comms.services.matching.on_rfq_change",
        "on_update_after_submit": ["ipsol_comms.services.matching.on_rfq_change",
                                   f"{_CASE}.on_document_event"],
        "before_submit": "ipsol_comms.services.confidentiality.check_rfq",
        "on_submit": f"{_CASE}.on_document_event",
        "on_cancel": f"{_CASE}.on_document_event",
    },
    "Supplier Quotation": dict(_case_filled, before_validate=["ipsol_comms.services.item_units.fix_units", "ipsol_comms.services.descriptions.tidy_descriptions"],
                               after_insert=f"{_CASE}.on_document_event",
                               on_trash=f"{_CASE}.on_document_event"),
    "Quotation": {
        "before_insert": f"{_QTN}.before_insert",
        "before_validate": [f"{_QTN}.before_validate", "ipsol_comms.services.descriptions.tidy_descriptions"],
        "validate": [f"{_QTN}.validate", f"{_CASE}.fill_trade_file"],
        "on_update": [f"{_QTN}.on_update", f"{_CASE}.on_document_event"],
        "on_submit": [f"{_QTN}.on_submit", f"{_CASE}.on_document_event"],
        "on_cancel": f"{_CASE}.on_document_event",
        "on_update_after_submit": f"{_CASE}.on_document_event",
    },
    "Sales Order": dict(_case_filled, before_validate=[f"{_ORD}.so_before_validate", _PARTY_ACC, "ipsol_comms.services.descriptions.tidy_descriptions"],
                        validate=[f"{_ORD}.so_validate", f"{_CASE}.fill_trade_file"],
                        before_submit=f"{_ORD}.so_before_submit",
                        on_submit=[f"{_CASE}.on_document_event",
                                   "ipsol_comms.services.payment_docs.create_for_order"]),
    "Purchase Order": dict(_case_filled, before_validate=[_PARTY_ACC, "ipsol_comms.services.item_units.fix_units", "ipsol_comms.services.payment_terms.fill_order_text", f"{_ORD}.po_before_validate", "ipsol_comms.services.descriptions.tidy_descriptions"], on_submit=[f"{_ORD}.po_on_submit", f"{_CASE}.on_document_event",
                                      "ipsol_comms.services.po_conversations.on_po_change"],
                           after_insert="ipsol_comms.services.po_conversations.on_po_change",
                           on_update_after_submit="ipsol_comms.services.po_conversations.on_po_change"),
    "Material Request": {"before_validate": "ipsol_comms.services.descriptions.tidy_descriptions"},
    "Delivery Note": _case_filled,
    "Sales Invoice": dict(_case_filled, before_validate=["ipsol_comms.services.shipping.si_before_validate", _PARTY_ACC],
                          before_submit="ipsol_comms.services.shipping.si_before_submit",
                          on_submit=[f"{_CASE}.on_document_event",
                                     "ipsol_comms.services.accounting.commission_invoice_submitted"]),
    "Purchase Invoice": dict(_case_filled, before_validate=_PARTY_ACC),
    "Payment Entry": {"on_submit": [f"{_CASE}.on_document_event", "ipsol_comms.services.payments.payment_entry_changed"],
                      "on_cancel": [f"{_CASE}.on_document_event", "ipsol_comms.services.payments.payment_entry_changed"]},
    "ToDo": {"after_insert": f"{_CASE}.on_todo_insert"},
    "Task": {"on_update": "ipsol_comms.services.project_conversations.on_task_update"},
    "IPSOL Conversation Link": {"after_insert": f"{_CASE}.on_conversation_link"},
    "Supplier": {
        "validate": "ipsol_comms.services.suppliers.validate_supplier",
        "on_update": "ipsol_comms.services.suppliers.ensure_rfq_contact",
    },
    "PCT Code": {"before_save": "ipsol_comms.services.landed_cost.pct_before_save"},
}

# The case number (Trade File) is an accounting dimension; these documents get
# the field too, so it flows from the Opportunity to every later document.
accounting_dimension_doctypes = ["Quotation", "Quotation Item", "Request for Quotation",
                                 "Supplier Quotation"]

after_install = "ipsol_comms.setup.after_install"
after_migrate = "ipsol_comms.setup.after_migrate"

override_whitelisted_methods = {
    "frappe.desk.reportview.get_count": "ipsol_comms.services.personal_list.get_count",
    "erpnext.buying.doctype.request_for_quotation.request_for_quotation.send_supplier_emails":
        "ipsol_comms.services.dispatch.resend_supplier_emails",
    # Owner rule: employees never export data (only Ahmad / Administrator).
    "frappe.desk.reportview.export_query": "ipsol_comms.services.export_guard.export_query",
    "frappe.desk.query_report.export_query": "ipsol_comms.services.export_guard.export_report",
    "frappe.core.doctype.data_export.exporter.export_data": "ipsol_comms.services.export_guard.export_data",
    "frappe.core.doctype.data_import.data_import.download_template": "ipsol_comms.services.export_guard.download_template",
}

doctype_js = {
    "Opportunity": ["public/js/opportunity.js", "public/js/opportunity_comparison.js", "public/js/opportunity_orders.js", "public/js/opportunity_logistics.js", "public/js/opportunity_cockpit.js"],
    "Trade File": "public/js/trade_file.js",
    "Costing Sheet": "public/js/costing_sheet.js",
    "Landed Cost Sheet": "public/js/landed_cost_sheet.js",
    "Landed Cost Settings": "public/js/landed_cost_settings.js",
    "Quotation": "public/js/quotation.js",
    "Sales Order": "public/js/sales_order.js",
    "Letter of Credit": "public/js/letter_of_credit.js",
    "Shipment File": "public/js/shipment_file.js",
    "Expense Entry": "public/js/expense_entry.js",
    "Quick Payment": "public/js/quick_payment.js",
    "Indent Order": "public/js/indent_order.js",
    "CAD Collection": "public/js/payment_doc.js",
    "Advance Payment": "public/js/payment_doc.js",
    "Delivery Note": "public/js/case_conversation.js",
    "Sales Invoice": ["public/js/case_conversation.js", "public/js/sales_invoice.js"],
    "Request for Quotation": "public/js/rfq.js",
    "Purchase Order": "public/js/purchase_order.js",
    "Project": "public/js/project.js",
    "Task": "public/js/task.js",
    "Outreach Account": "public/js/outreach_account.js",
    "Outreach Settings": "public/js/outreach_settings.js",
    "IPSOL Accounting Import": "public/js/accounting_import.js",
    "IPSOL Supplier Import": "public/js/supplier_import.js",
    "Marketing Campaign": "public/js/marketing_campaign.js",
    "Customer Visit": "public/js/customer_visit.js",
    "Marketing Bulletin": "public/js/marketing_bulletin.js",
    "Marketing Settings": "public/js/marketing_settings.js",
}
doctype_list_js = {
    "Opportunity": "public/js/opportunity_list.js",
    "Request for Quotation": "public/js/rfq_list.js",
    "Outreach Account": "public/js/outreach_account_list.js",
}
# The version in the address makes every browser load the new files after a
# deploy instead of a cached copy (the plain path was cached by browsers).
app_include_js = [f"/assets/ipsol_comms/js/shared.js?v={app_version}",
                  f"/assets/ipsol_comms/js/desk_home.js?v={app_version}"]
app_include_css = f"/assets/ipsol_comms/css/ipsol_comms.css?v={app_version}"

scheduler_events = {
    "daily": ["ipsol_comms.services.matching.reset_previous_day_counts",
              "ipsol_comms.services.cases.daily_refresh",
              "ipsol_comms.services.quotation.daily_follow_ups",
              "ipsol_comms.services.orders.daily_lc_reminders",
              "ipsol_comms.services.payment_docs.daily_payment_reminders",
              "ipsol_comms.services.accounting.daily_indent_refresh",
              "ipsol_comms.services.actions.close_paid_cases",
              "ipsol_comms.services.landed_cost.daily_actuals",
              "ipsol_comms.services.maintenance.daily"],
    "cron": {
        "0 8 * * *": ["ipsol_comms.services.actions.daily_digest"],
        # CBUAE publishes about 6 pm UAE = 7 pm Karachi (site time); 11 pm catches late updates.
        "30 19,23 * * 1-5": ["ipsol_comms.services.fx_rates.daily_cbuae_rates"],
        "0 18 * * 1-6": ["ipsol_comms.services.outreach.daily_summary"],
        "*/5 * * * *": [
            "ipsol_comms.services.outreach.send_due",
            "ipsol_comms.services.marketing.send_bulletins",
            "ipsol_comms.services.dispatch.process_queue",
            "ipsol_comms.services.dispatch.reconcile_email_queue",
            "ipsol_comms.services.matching.backfill_recent",
            "ipsol_comms.services.history.schedule_pending",
        ],
        "0 * * * *": [
            "ipsol_comms.services.deadlines.countdown",
            "ipsol_comms.services.dispatch.schedule_reminders",
            "ipsol_comms.services.marketing.send_follow_ups",
        ],
    }
}

# The approver role must exist before the Costing Sheet permissions are synced.
before_migrate = ["ipsol_comms.setup.ensure_approver_role"]

# Helpers for the IPSOL Quotation print format.
jinja = {"methods": ["ipsol_comms.services.quotation.print_terms",
                     "ipsol_comms.services.quotation.print_totals",
                     "ipsol_comms.services.quotation.quotation_number",
                     "ipsol_comms.services.quotation.description_chunks",
                     "ipsol_comms.services.quotation.readable_chunks",
                     "ipsol_comms.services.quotation.item_description",
                     "ipsol_comms.services.shipping.shipment_for_invoice",
                     "ipsol_comms.services.shipping.shipment_line",
                     "ipsol_comms.services.shipping.doc_signatory"]}


# IPSOL Desk: open desks refresh when something they count changes.
_DESK = "ipsol_comms.services.desk.notify"
for _dt in ("IPSOL Agent Question", "Opportunity", "Quotation", "Sales Order", "Request for Quotation",
            "Supplier Quotation", "Purchase Order", "Sales Invoice", "Purchase Invoice", "Communication",
            "IPSOL Email Delivery", "Costing Sheet", "Letter of Credit"):
    _ev = doc_events.setdefault(_dt, {})
    _cur = _ev.get("on_change")
    _ev["on_change"] = ([_cur] if isinstance(_cur, str) else list(_cur or [])) + [_DESK]
