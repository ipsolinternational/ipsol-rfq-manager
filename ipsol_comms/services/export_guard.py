"""Owner rule (Ahmad, 2-Jan-2027): employees never export data from the system.

Every export door of the desk is routed here: list/report "Export", script and query
reports "Export", and the Data Export tool. Only the allowed users (Administrator and
Ahmad Ali Khan, or the users listed in site config key `ipsol_export_allowed_users`)
may export. Every blocked attempt is logged.
"""
import frappe

DEFAULT_ALLOWED = ("Administrator", "ahmad.ali@ipsol-intl.com")


def allowed_users():
    extra = frappe.conf.get("ipsol_export_allowed_users") or []
    if isinstance(extra, str):
        extra = [x.strip() for x in extra.split(",") if x.strip()]
    return {u.lower() for u in DEFAULT_ALLOWED + tuple(extra)}


def may_export(user):
    """Pure check on the user id."""
    return (user or "").lower() in allowed_users()


def _guard(what):
    user = frappe.session.user
    if may_export(user):
        return
    frappe.log_error(title=f"IPSOL export blocked: {user}",
                     message=f"{user} tried to export ({what}) at {frappe.utils.now()}. Form: "
                             + str({k: v for k, v in (frappe.form_dict or {}).items() if k not in ("cmd",)})[:1500])
    frappe.throw("Exporting data is not allowed. Please ask Ahmad Ali Khan if you need a report.",
                 frappe.PermissionError, title="Export blocked")


@frappe.whitelist()
def export_query(*args, **kwargs):
    _guard("list / report view")
    from frappe.desk.reportview import export_query as original
    return original(*args, **kwargs)


@frappe.whitelist()
def export_report(*args, **kwargs):
    _guard("query / script report")
    from frappe.desk.query_report import export_query as original
    return original(*args, **kwargs)


@frappe.whitelist()
def export_data(*args, **kwargs):
    _guard("Data Export tool")
    from frappe.core.doctype.data_export.exporter import export_data as original
    return original(*args, **kwargs)


@frappe.whitelist()
def download_template(*args, **kwargs):
    _guard("Data Import template / export")
    from frappe.core.doctype.data_import.data_import import download_template as original
    return original(*args, **kwargs)
