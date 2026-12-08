app_name = "ipsol_comms"
app_title = "IPSOL Communications"
app_publisher = "IPSOL International"
app_description = "Company-aware CRM/RFQ email conversations, supplier invitations, reminders and manager dashboard"
app_email = ""
app_license = "MIT"
app_version = "0.4.5"
required_apps = ["erpnext"]

# Never overwrite a standard DocType implementation; extend the RFQ method needed
# to suppress ERPNext's supplier-portal/user creation path.
extend_doctype_class = {
    "Request for Quotation": ["ipsol_comms.rfq_extension.EmailOnlyRFQMixin"]
}

doc_events = {
    "Communication": {
        "after_insert": "ipsol_comms.services.matching.capture_creation_email",
        "on_update": "ipsol_comms.services.matching.on_communication_change"
    },
    "Opportunity": {
        "before_insert": "ipsol_comms.services.intake.set_company_from_mailbox",
        "after_insert": "ipsol_comms.services.matching.remember_new_opportunity",
        "on_update": "ipsol_comms.services.matching.on_opportunity_change"
    },
    "Request for Quotation": {
        "validate": "ipsol_comms.services.dispatch.set_company_sender",
        "on_update": "ipsol_comms.services.matching.on_rfq_change",
        "on_update_after_submit": "ipsol_comms.services.matching.on_rfq_change",
    },
    "Supplier": {
        "validate": "ipsol_comms.services.suppliers.validate_supplier"
    },
}

after_install = "ipsol_comms.setup.after_install"
after_migrate = "ipsol_comms.setup.after_migrate"

override_whitelisted_methods = {
    "frappe.desk.reportview.get_count": "ipsol_comms.services.personal_list.get_count",
    "erpnext.buying.doctype.request_for_quotation.request_for_quotation.send_supplier_emails":
        "ipsol_comms.services.dispatch.resend_supplier_emails",
}

doctype_js = {
    "Opportunity": "public/js/opportunity.js",
    "Request for Quotation": "public/js/rfq.js",
}
doctype_list_js = {
    "Opportunity": "public/js/opportunity_list.js",
    "Request for Quotation": "public/js/rfq_list.js",
}
# The version in the address makes every browser load the new files after a
# deploy instead of a cached copy (the plain path was cached by browsers).
app_include_js = f"/assets/ipsol_comms/js/shared.js?v={app_version}"
app_include_css = f"/assets/ipsol_comms/css/ipsol_comms.css?v={app_version}"

scheduler_events = {
    "daily": ["ipsol_comms.services.matching.reset_previous_day_counts"],
    "cron": {
        "*/5 * * * *": [
            "ipsol_comms.services.dispatch.process_queue",
            "ipsol_comms.services.dispatch.reconcile_email_queue",
            "ipsol_comms.services.matching.backfill_recent",
            "ipsol_comms.services.history.schedule_pending",
        ],
        "0 * * * *": [
            "ipsol_comms.services.dispatch.schedule_reminders",
        ],
    }
}
