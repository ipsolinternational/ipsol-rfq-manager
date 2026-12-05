"""Read-only deployment diagnostics. Never sends email or changes site config."""
import importlib
import platform
import frappe
from frappe.utils import cint
from ipsol_rfq_manager import __version__
from ipsol_rfq_manager.conversation_policy import DOCUMENT_TYPES


LEGACY_CONVERSATION_FIELDS = (
    "custom_customer_conversation", "custom_customer_email_threads",
    "custom_supplier_conversation", "custom_supplier_conversations", "custom_supplier_email_threads",
)
CONVERSATION_PANEL_FIELDS = ("ipsol_conversation_tab", "ipsol_conversation_section", "ipsol_conversation")


def _field_type(meta, fieldname):
    field = meta.get_field(fieldname) if meta else None
    return field.fieldtype if field else "Missing"


def _conversation_host(doctype, meta):
    """Describe installed fields without changing custom layouts or exposing data."""
    tab_type = _field_type(meta, "ipsol_conversation_tab")
    section_type = _field_type(meta, "ipsol_conversation_section")
    html_type = _field_type(meta, "ipsol_conversation")
    types_ready = (tab_type, section_type, html_type) == ("Tab Break", "Section Break", "HTML")
    ordered = getattr(meta, "fields", None) if meta else None
    layout_ready = False
    if not meta:
        layout_detail = "Document metadata is missing. Run the app migration."
    elif not isinstance(ordered, (list, tuple)) or not ordered:
        layout_detail = "Field order is unavailable; a separate conversation tab cannot be verified. Run the app migration and clear cache."
    else:
        names = [field.fieldname for field in ordered]
        layout_ready = (len(names) > len(CONVERSATION_PANEL_FIELDS)
            and names[-len(CONVERSATION_PANEL_FIELDS):] == list(CONVERSATION_PANEL_FIELDS)
            and all(names.count(name) == 1 for name in CONVERSATION_PANEL_FIELDS))
        layout_detail = ("Dedicated conversation tab, one section and HTML follow the existing document fields."
            if types_ready and layout_ready else
            "Conversation fields must end the form in this order: ipsol_conversation_tab, ipsol_conversation_section, ipsol_conversation. Run the app migration, clear cache and reload ERPNext; keep business fields outside this tab.")
        if not types_ready:
            layout_detail = "Conversation fields require the types Tab Break, Section Break and HTML respectively. " + layout_detail
    legacy = [{"fieldname": name, "fieldtype": _field_type(meta, name)}
              for name in LEGACY_CONVERSATION_FIELDS if meta and meta.has_field(name)]
    return {"doctype": doctype, "tab_type": tab_type, "section_type": section_type, "html_type": html_type,
            "types_ready": types_ready, "layout_ready": layout_ready, "layout_detail": layout_detail,
            "canonical_ready": types_ready and layout_ready, "legacy_fields": legacy}


@frappe.whitelist()
def check():
    if "System Manager" not in frappe.get_roles():
        frappe.throw("System Manager permission is required for deployment checks.", frappe.PermissionError)
    results = []
    def record(name, passed, detail):
        results.append({"check": name, "passed": bool(passed), "detail": detail})
    flags = {k: cint(frappe.conf.get(k)) for k in ("ipsol_customer_conversation_app", "ipsol_v13_customer_counters", "ipsol_v13_order_guard", "ipsol_free_automation", "ipsol_daily_procurement_summary", "ipsol_rfq_dispatch_enabled")}
    record("Conversation interface activation", flags["ipsol_customer_conversation_app"],
           "Enabled. Reload the browser after changing this setting." if flags["ipsol_customer_conversation_app"] else
           "Set ipsol_customer_conversation_app = 1 in site configuration, clear cache, then reload the browser to activate the app conversation interface.")
    schema = {
        **{dt: [*CONVERSATION_PANEL_FIELDS, "custom_unread_emails", "custom_emails_today", "custom_supplier_unread"] for dt in DOCUMENT_TYPES},
        "IPSOL Confidential Costing": ["company", "snapshot_digest", "costing_snapshot", "approval_status"],
        "IPSOL Sales Activity": ["company", "reference_doctype", "reference_name"],
        "IPSOL Shipment": ["company", "items", "documents"],
        "IPSOL Intercompany Deal": ["selling_company", "buying_company"],
        "IPSOL Supplier Intelligence": ["dashboard"], "IPSOL Management Dashboard": ["dashboard"],
        "IPSOL Supplier Price Intelligence": ["instructions"],
    }
    schema["Supplier Quotation"] += ["ipsol_price_entry_required", "ipsol_prices_reviewed", "ipsol_revises"]
    conversation_hosts = []
    for dt, fields in schema.items():
        meta = frappe.get_meta(dt) if frappe.db.exists("DocType", dt) else None
        missing = fields if not meta else [field for field in fields if not meta.has_field(field)]
        record(dt + " schema", not missing, "Missing: " + ", ".join(missing) if missing else "Installed")
        if dt in DOCUMENT_TYPES:
            conversation_hosts.append(_conversation_host(dt, meta))
    invalid_types = [row["doctype"] for row in conversation_hosts if not row["types_ready"]]
    record("Conversation field types", not invalid_types,
           "The app requires Tab Break, Section Break and HTML fields. Run the app migration, clear cache and reload ERPNext: " + ", ".join(invalid_types)
           if invalid_types else "App Tab Break, Section Break and HTML fields are installed for all supported document types.")
    invalid_layouts = [row["doctype"] for row in conversation_hosts if not row["canonical_ready"]]
    record("Conversation tab layout", not invalid_layouts,
           "A separate full-width conversation tab is not ready. Run the app migration, clear cache and reload ERPNext; review the layout details below: " + ", ".join(invalid_layouts)
           if invalid_layouts else "Each conversation tab is a separate final Tab Break / Section Break / HTML block; business fields remain outside it.")
    for path in (
        "erpnext.buying.doctype.request_for_quotation.request_for_quotation.make_supplier_quotation_from_rfq",
        "erpnext.selling.doctype.quotation.quotation.make_sales_order",
        "erpnext.buying.doctype.supplier_quotation.supplier_quotation.make_purchase_order",
        "erpnext.selling.doctype.sales_order.sales_order.make_inter_company_purchase_order",
    ):
        try:
            module, name = path.rsplit(".", 1)
            record(path, callable(getattr(importlib.import_module(module), name)), "Mapper available")
        except (ImportError, AttributeError):
            record(path, False, "Required native mapper unavailable")
    from frappe.utils.scheduler import is_scheduler_inactive
    record("Scheduler", not is_scheduler_inactive(), "Enable the scheduler and confirm workers in the hosting dashboard")
    record("Costing signature key", bool(frappe.conf.get("encryption_key")), "Site encryption key is present" if frappe.conf.get("encryption_key") else "Site encryption key is missing")
    scripts = frappe.get_list("Client Script", filters={"dt": ["in", list(DOCUMENT_TYPES)], "enabled": 1},
                             fields=["name", "dt", "view"], limit_page_length=1000)
    record("Legacy script review", not scripts, "Review enabled scripts below for duplicate conversation/counter logic; unrelated scripts may remain enabled")
    account_meta = frappe.get_meta("Email Account") if frappe.db.exists("DocType", "Email Account") else None
    has_account_company = bool(account_meta and account_meta.has_field("ipsol_company"))
    record("Email Account conversation company field", has_account_company,
           "Installed. Review each outgoing account's company below." if has_account_company else
           "Missing Email Account.ipsol_company. Run migration before configuring conversation sender accounts.")
    outgoing = []
    if account_meta:
        account_fields = [name for name in ("name", "email_id", "ipsol_company") if name == "name" or account_meta.has_field(name)]
        outgoing = frappe.get_list("Email Account", filters={"enable_outgoing": 1},
                                  fields=account_fields, limit_page_length=1000)
    server_scripts = []
    if frappe.db.exists("DocType", "Server Script"):
        meta = frappe.get_meta("Server Script")
        fields = [f for f in ("name", "script_type", "reference_doctype", "api_method") if f == "name" or meta.has_field(f)]
        server_scripts = frappe.get_list("Server Script", filters={"disabled": 0} if meta.has_field("disabled") else {},
                                         fields=fields, limit_page_length=1000)
    try:
        from frappe.utils.safe_exec import is_safe_exec_enabled
        server_scripts_enabled = bool(is_safe_exec_enabled())
    except (ImportError, AttributeError):
        server_scripts_enabled = None
    if server_scripts_enabled is None:
        server_script_note = "The effective Server Script execution state could not be read from this Frappe version. Review the bench configuration."
    elif server_scripts_enabled:
        server_script_note = "Server Script execution is enabled in the effective bench configuration. Review legacy records before conversation cutover."
    else:
        server_script_note = "Server Script execution is disabled in the effective bench configuration. Installed app Python hooks still run. Disable obsolete Server Script records explicitly; enabled event or API records can raise Server Scripts Disabled when triggered."
    record("Server Script execution", server_scripts_enabled is not None and (server_scripts_enabled or not server_scripts), server_script_note)
    return {"app_version": __version__, "python_version": platform.python_version(), "checks": results,
            "passed": all(r["passed"] for r in results), "flags": flags, "enabled_client_scripts": scripts,
            "conversation_hosts": conversation_hosts, "outgoing_accounts": outgoing, "enabled_server_scripts": server_scripts,
            "server_scripts_enabled": server_scripts_enabled, "server_scripts_note": server_script_note,
            "note": "This read-only inspection is not an integration test. Confirm company accounts, roles, configured workflows and customer print output on staging."}
