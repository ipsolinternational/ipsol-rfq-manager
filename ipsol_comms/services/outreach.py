"""Outbound marketing: introduction email -> visit email -> calls -> visit ->
company profile -> prequalification -> inquiry -> ERPNext Opportunity.

One Outreach Account per CRM Organization. A 5-minute job sends the automatic
emails from the marketing mailbox (Outreach Settings) within the daily limit;
replies, bounces and inquiries coming back to that mailbox move the status."""

import json

import frappe
from frappe.utils import (add_days, add_to_date, cint, get_datetime, getdate, now_datetime, nowdate,
                          strip_html)

from ipsol_comms.services import outreach_logic as logic

SETTINGS = "Outreach Settings"
DOCTYPE = "Outreach Account"


def settings():
    return frappe.get_cached_doc(SETTINGS)


def _rules(conf):
    return [{"caller": r.caller, "territories": r.territories, "sizes": r.sizes} for r in conf.caller_rules or []]


# ------------------------------------------------------------------ account
def account_validate(doc, method=None):
    org = frappe.db.get_value("CRM Organization", doc.organization,
                              ["territory", "no_of_employees", "industry", "website"], as_dict=True) or {}
    doc.territory = org.get("territory")
    doc.no_of_employees = org.get("no_of_employees")
    doc.industry = org.get("industry")
    doc.website = org.get("website")
    doc.priority = logic.priority(doc.no_of_employees)
    conf = settings()
    if not doc.company:
        doc.company = conf.company
    if not doc.caller:
        doc.caller = logic.match_caller(_rules(conf), doc.territory, doc.no_of_employees)
    if doc.decision_maker:
        contact = frappe.db.get_value("Contact", doc.decision_maker, ["email_id", "mobile_no", "phone"],
                                      as_dict=True) or {}
        changed = doc.is_new() or doc.has_value_changed("decision_maker")
        doc.email = (contact.get("email_id") if changed else doc.email) or doc.email or contact.get("email_id")
        doc.mobile = (contact.get("mobile_no") or contact.get("phone") if changed else doc.mobile) or doc.mobile
    if doc.status in ("Not Interested", "Bounced", "Unsubscribed", "Not a Fit"):
        doc.stop_emails = 1
    if doc.status == "Call Back Later" and doc.call_back_on:
        doc.next_call_on = doc.call_back_on
    if doc.visit_on and doc.status in logic.RANK and logic.RANK[doc.status] < logic.RANK["Visit Scheduled"]:
        doc.status = "Visit Scheduled"
    if doc.prequalified_on and logic.RANK.get(doc.status, 0) < logic.RANK["Prequalified"] \
            and doc.status not in logic.CLOSED:
        doc.status = "Prequalified"


def _get(name):
    doc = frappe.get_doc(DOCTYPE, name)
    doc.check_permission("write")
    return doc


# ------------------------------------------------------------------ sending
def _signature(account):
    acc = frappe.db.get_value("Email Account", account, ["signature", "add_signature"], as_dict=True) or {}
    return acc.signature if acc.get("add_signature") and acc.get("signature") else ""


def _context(acc):
    contact = frappe.db.get_value("Contact", acc.decision_maker,
                                  ["first_name", "last_name", "salutation", "designation"], as_dict=True) \
        if acc.decision_maker else None
    contact = contact or frappe._dict()
    name = " ".join(x for x in (contact.first_name, contact.last_name) if x) or ""
    return {"doc": acc, "account": acc, "organization": acc.organization, "company_name": acc.organization,
            "contact_name": name, "first_name": contact.first_name or "", "salutation": contact.salutation or "",
            "designation": contact.designation or "", "industry": acc.industry or "",
            "greeting": f"Dear {contact.salutation + ' ' if contact.salutation else ''}{name}".strip()
            if name else "Dear Sir / Madam"}


def _render(template, acc):
    tpl = frappe.get_doc("Email Template", template)
    ctx = _context(acc)
    subject = frappe.render_template(tpl.subject or "", ctx)
    body = tpl.response_html if tpl.use_html else frappe.utils.md_to_html(tpl.response or "")
    return subject, frappe.render_template(body or "", ctx)


def _attachments(conf):
    names = []
    for field in ("profile_file", "line_card_file", "authorization_file"):
        url = conf.get(field)
        if url:
            name = frappe.db.get_value("File", {"file_url": url}, "name")
            if name:
                names.append(name)
    return names


def send_email(acc, kind, conf=None, to=None):
    """kind: intro | visit | profile. Returns the Communication name."""
    from frappe.core.doctype.communication.email import make
    conf = conf or settings()
    template = {"intro": conf.intro_template, "visit": conf.visit_template, "profile": conf.profile_template}[kind]
    recipient = to or acc.email
    if not recipient:
        frappe.throw(f"{acc.organization}: no email address for the decision maker.")
    sender = frappe.db.get_value("Email Account", conf.email_account, "email_id")
    subject, body = _render(template, acc)
    signature = _signature(conf.email_account)
    if signature:
        body = f"{body}<br>{signature}"
    result = make(doctype=DOCTYPE, name=acc.name, content=body, subject=subject, sender=sender,
                  recipients=recipient, send_email=True, now=False,
                  attachments=_attachments(conf) if kind == "profile" else None)
    return result.get("name")


def _sent_today(conf):
    sender = frappe.db.get_value("Email Account", conf.email_account, "email_id")
    return frappe.db.count("Communication", {"reference_doctype": DOCTYPE, "sent_or_received": "Sent",
                                             "communication_medium": "Email", "sender": ["like", f"%{sender}%"],
                                             "creation": [">=", nowdate()]})


def send_due():
    """Every 5 minutes: send the share of today's emails that is due now."""
    conf = settings()
    if not cint(conf.enabled) or not conf.email_account:
        return {"paused": True}
    now = now_datetime()
    if now.weekday() == 6 or (now.weekday() == 5 and not cint(conf.send_on_saturday)):
        return {"closed": "day"}
    limit = cint(conf.daily_limit)
    sent = _sent_today(conf)
    n = logic.allowance(limit, sent, now.hour * 60 + now.minute, cint(conf.start_hour or 9) * 60,
                        cint(conf.end_hour or 17) * 60)
    done = []
    if n <= 0:
        return {"sent": 0}
    # visit emails first, so nobody waits longer than promised; then new introductions
    visit_before = add_to_date(now, days=-cint(conf.visit_after_days or 3))
    due = frappe.get_all(DOCTYPE, filters={"status": "Intro Email Sent", "stop_emails": 0,
                                           "intro_sent_on": ["<=", visit_before], "email": ["is", "set"]},
                         fields=["name"], order_by="priority asc, intro_sent_on asc", limit=n, pluck="name")
    kinds = [(x, "visit") for x in due]
    if len(kinds) < n:
        fresh = frappe.get_all(DOCTYPE, filters={"status": "Not Contacted", "stop_emails": 0,
                                                 "email": ["is", "set"]},
                               fields=["name"], order_by="priority asc, modified asc", limit=n - len(kinds),
                               pluck="name")
        kinds += [(x, "intro") for x in fresh]
    for name, kind in kinds:
        acc = frappe.get_doc(DOCTYPE, name)
        try:
            send_email(acc, kind, conf)
        except Exception as exc:
            frappe.db.rollback()
            frappe.log_error(title=f"Outreach email to {name} failed")
            frappe.db.set_value(DOCTYPE, name, {"last_email_error": str(exc)[:500], "stop_emails": 1},
                                update_modified=False)
            frappe.db.commit()
            continue
        if kind == "intro":
            acc.db_set({"status": logic.forward(acc.status, "Intro Email Sent"), "intro_sent_on": now_datetime(),
                        "last_email_error": None})
        else:
            next_call = getdate(add_days(nowdate(), cint(conf.call_after_days or 2)))
            acc.db_set({"status": logic.forward(acc.status, "Visit Email Sent"), "visit_sent_on": now_datetime(),
                        "next_call_on": acc.next_call_on or next_call, "last_email_error": None})
        frappe.db.commit()
        done.append([name, kind])
    return {"sent": len(done), "items": done}


# ------------------------------------------------------------------ incoming
def _account_for(comm):
    if comm.reference_doctype == DOCTYPE and comm.reference_name:
        return comm.reference_name
    sender = (comm.sender or "").lower()
    if "<" in sender:
        sender = sender.split("<")[-1].rstrip(">")
    name = frappe.db.get_value(DOCTYPE, {"email": sender}, "name")
    if name:
        return name
    domain = logic.domain_of(sender)
    if not domain or domain in logic.FREE_MAIL:
        return None
    rows = frappe.db.sql("""select a.name from `tabOutreach Account` a
        where a.website like %s limit 2""", (f"%{domain}%",))
    return rows[0][0] if len(rows) == 1 else None


def on_communication(doc, method=None):
    """Communication after_insert: replies, bounces and inquiries move the company."""
    if doc.communication_medium != "Email" or doc.sent_or_received != "Received":
        return
    try:
        _handle_incoming(doc)
    except Exception:
        frappe.log_error(title="Outreach: incoming email not processed")


def _handle_incoming(doc):
    body = doc.get("text_content") or ""
    if not body.strip():
        try:
            from frappe.core.utils import html2text
            body = html2text(doc.content or "")
        except Exception:
            body = strip_html((doc.content or "").replace("<br", "\n<br").replace("</p>", "</p>\n")
                              .replace("</div>", "</div>\n"))
    kind = logic.classify_incoming(doc.sender, doc.subject, body)
    names = []
    if kind == "bounce":
        for address in logic.bounced_addresses(body):
            names += frappe.get_all(DOCTYPE, filters={"email": address}, pluck="name")
    else:
        name = _account_for(doc)
        names = [name] if name else []
    for name in names:
        acc = frappe.get_doc(DOCTYPE, name)
        updates = {}
        if kind == "bounce":
            if acc.status in ("Not Contacted", "Intro Email Sent", "Visit Email Sent"):
                updates = {"status": "Bounced", "stop_emails": 1, "last_email_error": "Bounced: " + (doc.subject or "")}
        elif kind == "unsubscribe":
            updates = {"status": "Unsubscribed", "stop_emails": 1}
        elif kind == "not_interested":
            updates = {"stop_emails": 1, "replied_on": now_datetime()}
            if acc.status not in ("Prequalified", "Inquiry Received", "Opportunity Created"):
                updates["status"] = "Not Interested"
        elif kind == "inquiry" and acc.status not in ("Opportunity Created",):
            updates = {"status": "Inquiry Received", "stop_emails": 1, "inquiry_on": now_datetime()}
        else:
            updates = {"stop_emails": 1, "replied_on": now_datetime()}
            if acc.status in ("Not Contacted", "Intro Email Sent", "Visit Email Sent"):
                updates["status"] = "Replied"
                updates["next_call_on"] = getdate(nowdate())
        if updates:
            acc.db_set(updates)
        if doc.reference_doctype != DOCTYPE:
            # show the email on the company's timeline too
            doc.add_link(DOCTYPE, acc.name)
            doc.save(ignore_permissions=True)
        if kind in ("reply", "inquiry") and acc.caller:
            _todo(acc, "Inquiry received" if kind == "inquiry" else "Replied to our email",
                  doc.subject or "")


def _todo(acc, what, detail=""):
    if frappe.db.exists("ToDo", {"reference_type": DOCTYPE, "reference_name": acc.name, "status": "Open",
                                 "allocated_to": acc.caller, "description": ["like", f"{what}%"]}):
        return
    frappe.get_doc({"doctype": "ToDo", "allocated_to": acc.caller, "reference_type": DOCTYPE,
                    "reference_name": acc.name, "date": nowdate(), "priority": "High",
                    "description": f"{what}: {acc.organization}. {detail}".strip()}).insert(ignore_permissions=True)


# ------------------------------------------------------------------ buttons
@frappe.whitelist()
def log_call(account, outcome, notes=None, spoke_to=None, next_date=None):
    if outcome not in logic.CALL_OUTCOMES:
        frappe.throw("Pick a call outcome.")
    acc = _get(account)
    now = now_datetime()
    acc.append("calls", {"call_time": now, "caller": frappe.session.user, "outcome": outcome, "notes": notes,
                         "spoke_to": spoke_to, "next_date": next_date})
    acc.status = logic.status_after_call(acc.status, outcome)
    acc.last_call_on = now
    acc.last_call_outcome = outcome
    days = logic.OUTCOME_NEXT_CALL.get(outcome)
    if next_date:
        acc.next_call_on = getdate(next_date)
    elif days:
        acc.next_call_on = getdate(add_days(nowdate(), days))
    elif outcome in ("Visit Booked", "Not Interested", "Not a Fit"):
        acc.next_call_on = None
    if outcome == "Call Back Later":
        acc.call_back_on = getdate(next_date) if next_date else getdate(add_days(nowdate(), 7))
        acc.next_call_on = acc.call_back_on
    if outcome not in ("No Answer", "Wrong Number", "Gatekeeper - Call Again"):
        acc.stop_emails = 1     # a person has spoken to us: no more automatic emails
    if not acc.caller:
        acc.caller = frappe.session.user
    acc.save()
    _close_todos(acc)
    return {"status": acc.status, "next_call_on": acc.next_call_on}


@frappe.whitelist()
def schedule_visit(account, visit_on, place=None, attendees=None):
    acc = _get(account)
    acc.visit_on = get_datetime(visit_on)
    acc.visit_place = place
    acc.visit_attendees = attendees
    acc.status = logic.forward(acc.status, "Visit Scheduled") if acc.status not in logic.CLOSED \
        else "Visit Scheduled"
    acc.stop_emails = 1
    acc.next_call_on = None
    acc.save()
    if acc.caller:
        frappe.get_doc({"doctype": "ToDo", "allocated_to": acc.caller, "reference_type": DOCTYPE,
                        "reference_name": acc.name, "date": getdate(acc.visit_on),
                        "description": f"Visit {acc.organization} at {acc.visit_on} ({place or ''}). "
                                       f"Send the WhatsApp reminder the day before; write the visit report after."
                        }).insert(ignore_permissions=True)
    return {"status": acc.status}


@frappe.whitelist()
def share_profile(account, to=None):
    acc = _get(account)
    conf = settings()
    send_email(acc, "profile", conf, to=to or acc.email)
    acc.profile_shared_on = now_datetime()
    acc.stop_emails = 1
    if acc.status not in ("Prequalified", "Inquiry Received", "Opportunity Created"):
        acc.status = "Profile & Data Shared"
    acc.save()
    return {"status": acc.status}


@frappe.whitelist()
def mark_prequalified(account, vendor_code=None, notes=None):
    acc = _get(account)
    acc.prequalified_on = getdate(nowdate())
    acc.vendor_code = vendor_code or acc.vendor_code
    if notes:
        acc.prequal_notes = notes
    if acc.status not in ("Inquiry Received", "Opportunity Created"):
        acc.status = "Prequalified"
    acc.save()
    return {"status": acc.status}


def _customer_for(acc):
    name = frappe.db.get_value("Customer", {"customer_name": acc.organization}, "name")
    if name:
        return name
    selling = frappe.get_cached_doc("Selling Settings")
    group = selling.customer_group or frappe.db.get_value("Customer Group", {"is_group": 0}, "name")
    territory = selling.territory or frappe.db.get_value("Territory", {"is_group": 0}, "name") or "All Territories"
    customer = frappe.get_doc({"doctype": "Customer", "customer_name": acc.organization, "customer_type": "Company",
                               "customer_group": group, "territory": territory, "website": acc.website})
    customer.insert(ignore_permissions=True)
    if acc.decision_maker:
        contact = frappe.get_doc("Contact", acc.decision_maker)
        if not any(l.link_doctype == "Customer" and l.link_name == customer.name for l in contact.links):
            contact.append("links", {"link_doctype": "Customer", "link_name": customer.name})
            contact.save(ignore_permissions=True)
    return customer.name


@frappe.whitelist()
def create_opportunity(account):
    acc = _get(account)
    if acc.opportunity:
        return acc.opportunity
    customer = _customer_for(acc)
    opp = frappe.get_doc({"doctype": "Opportunity", "opportunity_from": "Customer", "party_name": customer,
                          "company": acc.company or settings().company, "contact_person": acc.decision_maker,
                          "contact_email": acc.email, "source": None, "status": "Open"})
    opp.flags.ignore_mandatory = True
    opp.insert()
    acc.customer = customer
    acc.opportunity = opp.name
    acc.status = "Opportunity Created"
    acc.stop_emails = 1
    acc.save()
    return opp.name


def _close_todos(acc):
    for name in frappe.get_all("ToDo", filters={"reference_type": DOCTYPE, "reference_name": acc.name,
                                                "status": "Open", "allocated_to": frappe.session.user,
                                                "description": ["like", "Replied%"]}, pluck="name"):
        frappe.db.set_value("ToDo", name, "status", "Closed")


# ------------------------------------------------------------------ set-up and import
@frappe.whitelist()
def create_accounts():
    """One Outreach Account for every CRM Organization (in the background)."""
    frappe.only_for(("System Manager", "Sales Manager"))
    frappe.enqueue("ipsol_comms.services.outreach.create_accounts_job", queue="long", timeout=3600,
                   job_id="ipsol-outreach-accounts", deduplicate=True)
    return "queued"


def create_accounts_job():
    existing = set(frappe.get_all(DOCTYPE, pluck="name"))
    made = 0
    for org in frappe.get_all("CRM Organization", pluck="name"):
        if org in existing:
            continue
        frappe.get_doc({"doctype": DOCTYPE, "organization": org}).insert(ignore_permissions=True)
        made += 1
        if made % 200 == 0:
            frappe.db.commit()
    frappe.db.commit()
    return made


@frappe.whitelist()
def reassign_callers():
    """Apply the caller rules again to companies nobody has called yet."""
    frappe.only_for(("System Manager", "Sales Manager"))
    conf = settings()
    rules = _rules(conf)
    changed = 0
    for row in frappe.get_all(DOCTYPE, filters={"status": ["in", ["Not Contacted", "Intro Email Sent",
                                                                  "Visit Email Sent"]]},
                              fields=["name", "territory", "no_of_employees", "caller"]):
        caller = logic.match_caller(rules, row.territory, row.no_of_employees)
        if caller and caller != row.caller:
            frappe.db.set_value(DOCTYPE, row.name, "caller", caller, update_modified=False)
            changed += 1
    return changed


def _rows_from_file(file_url):
    from frappe.utils.csvutils import read_csv_content
    from frappe.utils.xlsxutils import read_xlsx_file_from_attached_file
    if file_url.lower().endswith((".xlsx", ".xlsm")):
        rows = read_xlsx_file_from_attached_file(file_url=file_url)
    else:
        content = frappe.get_doc("File", {"file_url": file_url}).get_content()
        rows = read_csv_content(content)
    rows = [[("" if c is None else str(c)).strip() for c in r] for r in rows if any(r)]
    if not rows:
        return []
    header = [h.lower() for h in rows[0]]

    def col(*names):
        for n in names:
            for i, h in enumerate(header):
                if h.startswith(n):
                    return i
        return None
    idx = {"company": col("company", "organization"), "name": col("contact", "name"),
           "designation": col("designation", "title"), "role": col("role"), "email": col("email"),
           "mobile": col("mobile", "phone", "whatsapp"), "city": col("city")}
    out = []
    for r in rows[1:]:
        out.append({k: (r[i] if i is not None and i < len(r) else "") for k, i in idx.items()})
    return out


def _organization(company, email):
    name = frappe.db.get_value("CRM Organization", {"organization_name": company}, "name") \
        or frappe.db.get_value("CRM Organization", company, "name")
    if name:
        return name
    domain = logic.domain_of(email)
    if domain and domain not in logic.FREE_MAIL:
        rows = frappe.db.sql("select name from `tabCRM Organization` where website like %s limit 2",
                             (f"%{domain}%",))
        if len(rows) == 1:
            return rows[0][0]
    org = frappe.get_doc({"doctype": "CRM Organization", "organization_name": company,
                          "website": domain if domain and domain not in logic.FREE_MAIL else None})
    org.insert(ignore_permissions=True)
    return org.name


def _contact(row, org):
    email = (row.get("email") or "").strip().lower()
    name = frappe.db.get_value("Contact Email", {"email_id": email}, "parent") if email else None
    parts = (row.get("name") or "").split(" ", 1)
    if name:
        contact = frappe.get_doc("Contact", name)
    else:
        contact = frappe.new_doc("Contact")
        contact.first_name = parts[0] or (email.split("@")[0] if email else org)
        contact.last_name = parts[1] if len(parts) > 1 else None
        if email:
            contact.append("email_ids", {"email_id": email, "is_primary": 1})
    contact.company_name = org
    if row.get("designation"):
        contact.designation = row["designation"]
    mobile = row.get("mobile")
    if mobile and not any(p.phone == mobile for p in contact.phone_nos):
        contact.append("phone_nos", {"phone": mobile, "is_primary_mobile_no": 1})
    contact.save(ignore_permissions=True) if contact.name else contact.insert(ignore_permissions=True)
    return contact.name


@frappe.whitelist()
def import_contacts(file_url=None):
    frappe.only_for(("System Manager", "Sales Manager"))
    conf = frappe.get_doc(SETTINGS)
    file_url = file_url or conf.import_file
    if not file_url:
        frappe.throw("Attach the contact list first.")
    rows = _rows_from_file(file_url)
    stats = {"rows": len(rows), "contacts": 0, "new_companies": 0, "decision_makers": 0, "skipped": 0}
    errors = []
    for i, row in enumerate(rows, start=2):
        company = row.get("company")
        if not company or not (row.get("email") or row.get("mobile")):
            stats["skipped"] += 1
            continue
        try:
            before = frappe.db.exists("CRM Organization", {"organization_name": company})
            org = _organization(company, row.get("email"))
            if not before and not frappe.db.exists("CRM Organization", company):
                stats["new_companies"] += 1
            contact = _contact(row, org)
            stats["contacts"] += 1
            acc_name = frappe.db.exists(DOCTYPE, org)
            acc = frappe.get_doc(DOCTYPE, acc_name) if acc_name else frappe.get_doc({"doctype": DOCTYPE,
                                                                                      "organization": org})
            role = (row.get("role") or "").lower()
            if row.get("email") and ("decision" in role or not acc.decision_maker):
                acc.decision_maker = contact
                acc.email = row["email"].strip().lower()
                acc.mobile = row.get("mobile") or acc.mobile
                if "decision" in role:
                    stats["decision_makers"] += 1
            acc.save(ignore_permissions=True) if acc_name else acc.insert(ignore_permissions=True)
        except Exception as exc:
            frappe.db.rollback()
            errors.append(f"Row {i} ({company}): {str(exc)[:120]}")
            continue
        if i % 100 == 0:
            frappe.db.commit()
    summary = (f"{nowdate()}: {stats['rows']} rows, {stats['contacts']} contacts, "
               f"{stats['decision_makers']} decision makers, {stats['new_companies']} new companies, "
               f"{stats['skipped']} skipped, {len(errors)} errors")
    if errors:
        summary += "\n" + "\n".join(errors[:20])
    frappe.db.set_single_value(SETTINGS, "last_import_result", summary)
    return {"summary": summary, **stats}


# ------------------------------------------------------------------ reporting
def calls_due(today=None):
    """For the Action Center: calls, replies, visits and reports due."""
    today = getdate(today or nowdate())
    rows = frappe.get_all(DOCTYPE, filters={"status": ["not in", list(logic.CLOSED) + ["Prequalified"]],
                                            "next_call_on": ["<=", today], "caller": ["is", "set"]},
                          fields=["name", "organization", "caller", "status", "next_call_on", "no_of_employees"],
                          order_by="priority asc", limit=5000)
    visits = frappe.get_all(DOCTYPE, filters={"status": "Visit Scheduled", "visit_on": ["is", "set"]},
                            fields=["name", "organization", "caller", "visit_on", "visit_report"], limit=2000)
    return rows, visits


def daily_summary():
    """18:00, Monday to Saturday: the day's numbers to the marketing mailbox owner."""
    conf = settings()
    if not conf.email_account:
        return
    today = nowdate()
    sent = _sent_today(conf)
    count = lambda f: frappe.db.count(DOCTYPE, f)  # noqa: E731
    replies = count({"replied_on": [">=", today]})
    bounced = count({"status": "Bounced", "modified": [">=", today]})
    calls = frappe.db.sql("""select c.caller, count(*) from `tabIPSOL Outreach Call` c
        where c.call_time >= %s group by c.caller""", today)
    by_status = frappe.db.sql(f"select status, count(*) from `tab{DOCTYPE}` group by status order by count(*) desc")
    recipient = frappe.db.get_value("Email Account", conf.email_account, "email_id")
    lines = [f"Emails sent today: {sent} (limit {conf.daily_limit})", f"Replies today: {replies}",
             f"Bounces today: {bounced}", "", "Calls logged today:"]
    lines += [f"  {frappe.utils.get_fullname(c) or c}: {n}" for c, n in calls] or ["  none"]
    lines += ["", "Companies by status:"] + [f"  {s}: {n}" for s, n in by_status]
    if sent and bounced and bounced * 100.0 / sent > 3:
        lines.insert(0, "WARNING: bounces above 3% today. Check the addresses before tomorrow's sending.\n")
    frappe.sendmail(recipients=[recipient], subject=f"Outreach summary {today}",
                    message="<br>".join(frappe.utils.escape_html(x) for x in lines), delayed=False)


@frappe.whitelist()
def send_test(kind="intro"):
    """Send one email of each kind to yourself, as a customer would see it."""
    frappe.only_for(("System Manager", "Sales Manager"))
    conf = settings()
    name = frappe.db.get_value(DOCTYPE, {"decision_maker": ["is", "set"]}, "name") or \
        frappe.db.get_value(DOCTYPE, {}, "name")
    acc = frappe.get_doc(DOCTYPE, name) if name else frappe._dict(organization="Sample Company Limited",
                                                                   name="sample", decision_maker=None)
    template = {"intro": conf.intro_template, "visit": conf.visit_template, "profile": conf.profile_template}[kind]
    subject, body = _render(template, acc)
    signature = _signature(conf.email_account)
    sender = frappe.db.get_value("Email Account", conf.email_account, "email_id")
    me = frappe.db.get_value("User", frappe.session.user, "email")
    frappe.sendmail(recipients=[me], sender=sender, subject="[TEST] " + subject,
                    message=body + ("<br>" + signature if signature else ""),
                    attachments=[{"fid": f} for f in _attachments(conf)] if kind == "profile" else None,
                    delayed=False)
    return me
