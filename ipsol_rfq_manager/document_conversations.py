"""Compatibility entry points; the unified service owns scope and permissions."""
import frappe
from ipsol_rfq_manager.unified_conversations import (
    headers as unified_headers, message, set_read, set_link, compose_context,
)


@frappe.whitelist()
def headers(doctype, name, start=0):
    # Preserve the original endpoint's list response for cached older clients.
    return unified_headers(doctype, name, start=start, page_length=50)["rows"]


__all__ = ["headers", "message", "set_read", "set_link", "compose_context"]
