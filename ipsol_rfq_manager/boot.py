import frappe
from frappe.utils import cint
from ipsol_rfq_manager import __version__


def extend_bootinfo(bootinfo):
    bootinfo.ipsol_customer_conversation_app = bool(cint(frappe.conf.get("ipsol_customer_conversation_app")))
    bootinfo.ipsol_rfq_manager_version = __version__
