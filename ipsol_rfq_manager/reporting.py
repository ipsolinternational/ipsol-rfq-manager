"""Shared, permission-neutral output helpers. Callers must authorize every row."""
from html import escape


def spreadsheet_value(value):
    """Keep externally supplied names/descriptions from becoming Excel formulas."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def table_html(title, columns, rows, note=""):
    heading = "".join("<th>" + escape(str(label)) + "</th>" for _, label in columns)
    body = "".join(
        "<tr>" + "".join("<td>" + escape(str(row.get(key) if row.get(key) is not None else ""))
                         + "</td>" for key, _ in columns) + "</tr>" for row in rows
    )
    return ("<html><head><meta charset='utf-8'><style>"
            "body{font:10px sans-serif}table{border-collapse:collapse;width:100%}"
            "td,th{border:1px solid #aaa;padding:5px;text-align:left}"
            "thead{display:table-header-group}tr{page-break-inside:avoid}"
            "</style></head><body><h2>" + escape(title) + "</h2><p>" + escape(note)
            + "</p><table><thead><tr>" + heading + "</tr></thead><tbody>" + body
            + "</tbody></table></body></html>")


def download(title, columns, rows, format="xlsx", note=""):
    import frappe
    if format not in ("xlsx", "pdf"):
        frappe.throw("Choose Excel or PDF.")
    if format == "xlsx":
        from frappe.utils.xlsxutils import make_xlsx
        data = [[label for _, label in columns]]
        data.extend([[spreadsheet_value(row.get(key)) for key, _ in columns] for row in rows])
        content = make_xlsx(data, title[:31]).getvalue()
    else:
        from frappe.utils.pdf import get_pdf
        content = get_pdf(table_html(title, columns, rows, note), {"orientation": "Landscape"})
    frappe.response.update({"filename": title + "." + format, "filecontent": content, "type": "binary"})
