"""Read-only deployment diagnostics. Never sends email or changes site config."""
import importlib
import platform
import frappe
from frappe.utils import cint
from ipsol_rfq_manager import __version__
from ipsol_rfq_manager.conversation_policy import DOCUMENT_TYPES


@frappe.whitelist()
def check():
    if "System Manager" not in frappe.get_roles():
        frappe.throw("System Manager permission is required for deployment checks.", frappe.PermissionError)
    results = []
    def record(name, passed, detail):
        results.append({"check": name, "passed": bool(passed), "detail": detail})
    for dt, fields in {
        **{dt: ["ipsol_conversation", "custom_unread_emails", "custom_emails_today", "custom_supplier_unread"] for dt in DOCUMENT_TYPES},
        "Supplier Quotation": ["ipsol_conversation", "ipsol_price_entry_required", "ipsol_prices_reviewed", "ipsol_revises"],
        "IPSOL Confidential Costing": ["company", "snapshot_digest", "costing_snapshot", "approval_status"],
        "IPSOL Sales Activity": ["company", "reference_doctype", "reference_name"],
        "IPSOL Shipment": ["company", "items", "documents"],
        "IPSOL Intercompany Deal": ["selling_company", "buying_company"],
        "IPSOL Supplier Intelligence": ["dashboard"], "IPSOL Management Dashboard": ["dashboard"],
        "IPSOL Supplier Price Intelligence": ["instructions"],
    }.items():
        missing = fields if not frappe.db.exists("DocType", dt) else [f for f in fields if not frappe.get_meta(dt).has_field(f)]
        record(dt + " schema", not missing, "Missing: " + ", ".join(missing) if missing else "Installed")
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
    flags = {k: cint(frappe.conf.get(k)) for k in ("ipsol_customer_conversation_app", "ipsol_v13_customer_counters", "ipsol_v13_order_guard", "ipsol_free_automation", "ipsol_daily_procurement_summary", "ipsol_rfq_dispatch_enabled")}
    scripts = frappe.get_list("Client Script", filters={"dt": ["in", list(DOCUMENT_TYPES)], "enabled": 1},
                             fields=["name", "dt", "view"], limit_page_length=1000)
    record("Legacy script review", not scripts, "Review enabled scripts below for duplicate conversation/counter logic; unrelated scripts may remain enabled")
    outgoing = frappe.get_list("Email Account", filters={"enable_outgoing": 1},
                               fields=["name", "email_id", "ipsol_company"], limit_page_length=1000)
    server_scripts = []
    if frappe.db.exists("DocType", "Server Script"):
        meta = frappe.get_meta("Server Script")
        fields = [f for f in ("name", "script_type", "reference_doctype", "api_method") if f == "name" or meta.has_field(f)]
        server_scripts = frappe.get_list("Server Script", filters={"disabled": 0} if meta.has_field("disabled") else {},
                                         fields=fields, limit_page_length=1000)
    return {"app_version": __version__, "python_version": platform.python_version(), "checks": results,
            "passed": all(r["passed"] for r in results), "flags": flags, "enabled_client_scripts": scripts,
            "outgoing_accounts": outgoing, "enabled_server_scripts": server_scripts,
            "server_scripts_enabled": bool(cint(frappe.conf.get("server_script_enabled"))),
            "note": "This read-only inspection is not an integration test. Confirm company accounts, roles, configured workflows and customer print output on staging."}
