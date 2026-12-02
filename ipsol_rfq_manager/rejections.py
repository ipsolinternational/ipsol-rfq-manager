import hashlib
import frappe

def key(email):
    return "ipsol_rejected_" + hashlib.sha256(email.strip().lower().encode()).hexdigest()

def blocked(email):
    return bool(email and frappe.db.get_default(key(email)))

def permanent(code, message):
    if isinstance(message, bytes):
        message = message.decode("utf-8", "replace")
    message = message.lower()
    return int(code) in (550, 551, 553) and any(
        x in message for x in ("5.1.1", "user unknown", "no such user", "mailbox does not exist", "recipient address rejected: user unknown", "invalid recipient")
    )

def record(email, code, message):
    if permanent(code, message):
        frappe.db.set_default(key(email), str(code))
        return True
    return False
