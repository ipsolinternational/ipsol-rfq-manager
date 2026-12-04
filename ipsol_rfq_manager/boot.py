import frappe

def extend_bootinfo(bootinfo):
    bootinfo.ipsol_customer_conversation_app = bool(int(frappe.conf.get("ipsol_customer_conversation_app") or 0))
