"""Marketing campaigns: customer visits, thank-you emails, automatic follow-ups
until an inquiry arrives, the monthly bulletin, and the campaign dashboard.

Flow of a visit (Customer Visit):
  report saved -> thank-you email prepared (End User or EPC wording) ->
  "Send Thank-you Email" (one click, from Marketing Settings' mailbox) ->
  follow-ups on day 3 / 7 / 14 / 30 as replies in the same thread ->
  stopped as soon as the company replies or an Opportunity is created ->
  after the last follow-up a to-do to call the main contact.
The rules live in marketing_logic (unit-tested)."""

from urllib.parse import quote

import frappe
from frappe.utils import (cint, escape_html, format_date, get_datetime, get_url, getdate,
                          now_datetime, nowdate, strip_html)

from ipsol_comms.services import marketing_logic as logic

SETTINGS = "Marketing Settings"
VISIT = "Customer Visit"
CAMPAIGN = "Marketing Campaign"
BULLETIN = "Marketing Bulletin"
INTERNAL = ("ipsol-intl.com", "ngt-fzco.ae")
PRINCIPALS = "JC Valves, BHDT, Fitinox, Sealumet and Kaike"
DEFAULT_GROUP = {logic.EPC: "EPC & Turnkey Contractors", logic.END_USER: "Other Industrial End Users",
                 logic.TRADER: "Industrial Materials Traders", logic.OTHER: "General Commercial Customers"}


def settings():
    return frappe.get_cached_doc(SETTINGS)


def _sender(conf=None):
    conf = conf or settings()
    if not conf.email_account:
        frappe.throw("Set 'Send From (Email Account)' in Marketing Settings.")
    email = frappe.db.get_value("Email Account", conf.email_account, "email_id")
    if not email:
        frappe.throw("The Marketing Settings email account has no email address.")
    return email


def _sender_name(conf=None):
    conf = conf or settings()
    user = frappe.db.get_value("User", {"email": _sender(conf)}, "full_name")
    return user or "Ahmad Ali Khan"


def brand(company):
    abbr = frappe.get_cached_value("Company", company, "abbr") if company else None
    return "NIKEON General Trading" if abbr == "NGT" else "IPSOL International"


def _signature(conf=None):
    from ipsol_comms.services.outreach import _signature as outreach_signature
    return outreach_signature((conf or settings()).email_account)


def _attachments(conf=None):
    conf = conf or settings()
    urls = [conf.get("profile_file"), conf.get("line_card_file")]
    if not any(urls) and frappe.db.exists("DocType", "Outreach Settings"):
        out = frappe.get_cached_doc("Outreach Settings")
        urls = [out.get("profile_file"), out.get("line_card_file")]
    names = []
    for url in urls:
        name = url and frappe.db.get_value("File", {"file_url": url}, "name")
        if name:
            names.append(name)
    return names


# ------------------------------------------------------------------- visit
def _group_type(customer):
    group = frappe.db.get_value("Customer", customer, "customer_group")
    parent = frappe.db.get_value("Customer Group", group, "parent_customer_group") if group else None
    return logic.customer_type(group, parent)


def _sync_contact(person, customer, organization):
    """Create or link the Contact of a person met (matched by email)."""
    email = (person.email or "").strip().lower()
    if not email:
        return
    name = person.contact or frappe.db.get_value("Contact Email", {"email_id": email, "parenttype": "Contact"},
                                                  "parent")
    if name and frappe.db.exists("Contact", name):
        contact = frappe.get_doc("Contact", name)
        changed = False
        if person.designation and not contact.designation:
            contact.designation, changed = person.designation, True
        if person.mobile and not any(p.phone == person.mobile for p in contact.phone_nos):
            contact.append("phone_nos", {"phone": person.mobile, "is_primary_mobile_no": not contact.mobile_no})
            changed = True
        if customer and not any(l.link_doctype == "Customer" and l.link_name == customer for l in contact.links):
            contact.append("links", {"link_doctype": "Customer", "link_name": customer})
            changed = True
        if changed:
            contact.flags.ignore_permissions = True
            contact.save()
        person.contact = contact.name
        return
    parts = (person.full_name or email).strip().split(" ", 1)
    contact = frappe.get_doc({
        "doctype": "Contact", "first_name": parts[0], "last_name": parts[1] if len(parts) > 1 else "",
        "designation": person.designation, "company_name": organization,
        "email_ids": [{"email_id": email, "is_primary": 1}],
        "phone_nos": [{"phone": person.mobile, "is_primary_mobile_no": 1}] if person.mobile else [],
        "links": [{"link_doctype": "Customer", "link_name": customer}] if customer else [],
    })
    contact.insert(ignore_permissions=True)
    person.contact = contact.name


def _visit_status(doc):
    if doc.status in logic.FINAL or doc.status == "Following Up":
        return doc.status
    return "Email Ready" if strip_html(doc.email_body or "").strip() else "Draft Report"


def visit_validate(doc, method=None):
    conf = settings()
    doc.company = doc.company or conf.company or frappe.defaults.get_user_default("Company")
    if not doc.customer and not (doc.prospect_name or "").strip():
        frappe.throw("Choose the Existing Customer, or type the New Prospect company name.")
    doc.organization_name = doc.customer or doc.prospect_name.strip()
    if doc.customer and (not doc.customer_type or doc.has_value_changed("customer")):
        doc.customer_type = _group_type(doc.customer)
    doc.customer_type = doc.customer_type or logic.OTHER
    if doc.campaign and not frappe.db.exists(CAMPAIGN, doc.campaign):
        frappe.throw(f"Campaign {doc.campaign} does not exist.")
    for person in doc.persons:
        person.email = (person.email or "").strip().lower() or None
        try:
            _sync_contact(person, doc.customer, doc.organization_name)
        except Exception:
            frappe.log_error(title="Marketing: contact sync failed")
    if not doc.email_sent_on and not strip_html(doc.email_body or "").strip():
        doc.email_subject, doc.email_body = _render_thank_you(doc, conf)
    doc.status = _visit_status(doc)


def visit_on_update(doc, method=None):
    if doc.campaign:
        update_campaign_stats(doc.campaign)
    if doc.has_value_changed("campaign") and doc.get_doc_before_save() \
            and doc.get_doc_before_save().campaign:
        update_campaign_stats(doc.get_doc_before_save().campaign)


def _projects(doc):
    return [{"project_name": p.project_name, "end_client": p.end_client, "stage": p.stage,
             "expected_rfq": format_date(p.expected_rfq) if p.expected_rfq else "", "scope": p.scope}
            for p in doc.get("projects") or []]


def _context(doc, conf=None, follow_up=0):
    conf = conf or settings()
    persons = [p.as_dict() for p in doc.persons]
    return {
        "doc": doc, "visit": doc, "greeting": logic.greeting(persons), "organization": doc.organization_name,
        "visit_date": format_date(doc.visit_date), "brand": brand(doc.company),
        "customer_type": doc.customer_type, "discussion": doc.discussion or "",
        "interests": doc.interests or "", "requirements": doc.requirements or "",
        "projects": _projects(doc), "next_shutdown": format_date(doc.next_shutdown) if doc.next_shutdown else "",
        "critical_spares": doc.critical_spares or "", "rfq_email": conf.rfq_email or _sender(conf),
        "sender_name": _sender_name(conf), "principals": PRINCIPALS, "follow_up": follow_up,
        "profile_given": cint(doc.profile_book_given),
    }


def _template_name(doc, conf, follow_up=0):
    epc = doc.customer_type == logic.EPC
    if not follow_up:
        name = conf.thank_you_epc if epc else conf.thank_you_end_user
    else:
        prefix = conf.follow_up_prefix or "IPSOL Visit - Follow-up"
        name = f"{prefix} {follow_up} - {'EPC' if epc else 'End User'}"
    if not name or not frappe.db.exists("Email Template", name):
        frappe.throw(f"Email Template '{name}' is missing: check Marketing Settings.")
    return name


def _render(doc, conf, follow_up=0):
    tpl = frappe.get_doc("Email Template", _template_name(doc, conf, follow_up))
    ctx = _context(doc, conf, follow_up)
    body = tpl.response_html if tpl.use_html else frappe.utils.md_to_html(tpl.response or "")
    return frappe.render_template(tpl.subject or "", ctx).strip(), frappe.render_template(body or "", ctx)


def _render_thank_you(doc, conf):
    try:
        return _render(doc, conf, 0)
    except Exception:
        frappe.log_error(title="Marketing: thank-you template failed")
        return doc.email_subject, doc.email_body


def _visit(name, perm="write"):
    doc = frappe.get_doc(VISIT, name)
    doc.check_permission(perm)
    return doc


@frappe.whitelist()
def prepare_email(visit):
    """Rebuild the thank-you email from the template (overwrites manual edits)."""
    doc = _visit(visit)
    if doc.email_sent_on:
        frappe.throw("The thank-you email was already sent.")
    doc.email_subject, doc.email_body = _render(doc, settings(), 0)
    doc.save()
    return {"subject": doc.email_subject}


def _send(doc, subject, body, to, cc=None, attachments=None, in_reply_to=None, conf=None):
    from frappe.core.doctype.communication.email import make
    conf = conf or settings()
    signature = _signature(conf)
    content = f"{body}<br>{signature}" if signature else body
    result = make(doctype=doc.doctype, name=doc.name, content=content, subject=subject, sender=_sender(conf),
                  recipients=", ".join(to), cc=", ".join(cc or []) or None, send_email=True, now=False,
                  attachments=attachments or None, in_reply_to=in_reply_to)
    return result.get("name")


@frappe.whitelist()
def send_thank_you(visit):
    """One click: send the thank-you email and start the follow-ups."""
    doc = _visit(visit)
    conf = settings()
    if doc.email_sent_on:
        frappe.throw("The thank-you email was already sent.")
    to, cc = logic.split_recipients([p.as_dict() for p in doc.persons])
    if not to:
        frappe.throw("Add the email address of at least one key person (Include in Emails ticked).")
    if conf.cc_email and conf.cc_email.lower() not in to + cc:
        cc.append(conf.cc_email.lower())
    subject = (doc.email_subject or "").strip() or f"Thank you for meeting - {brand(doc.company)}"
    if not strip_html(doc.email_body or "").strip():
        frappe.throw("The email is empty: click 'Prepare Email' first.")
    comm = _send(doc, subject, doc.email_body, to, cc,
                 attachments=_attachments(conf) if cint(doc.attach_profile) else None, conf=conf)
    sent = now_datetime()
    days = logic.parse_days(conf.follow_up_days)
    values = {"email_sent_on": sent, "email_to": ", ".join(to + cc), "email_communication": comm,
              "email_subject": subject, "follow_ups_sent": 0}
    if cint(doc.follow_ups_enabled):
        values.update(status="Following Up", next_follow_up_on=logic.next_follow_up(getdate(sent), 0, days))
    else:
        values.update(status="Stopped", stop_reason="Automatic follow-ups switched off")
    doc.db_set(values)
    if doc.campaign:
        update_campaign_stats(doc.campaign)
    return {"communication": comm, "to": values["email_to"], "next": values.get("next_follow_up_on")}


@frappe.whitelist()
def stop_follow_ups(visit, reason=None):
    doc = _visit(visit)
    doc.db_set({"status": "Stopped", "follow_ups_enabled": 0, "next_follow_up_on": None,
                "stop_reason": reason or f"Stopped by {frappe.session.user}"})
    return True


@frappe.whitelist()
def resume_follow_ups(visit):
    doc = _visit(visit)
    if not doc.email_sent_on:
        frappe.throw("Send the thank-you email first.")
    days = logic.parse_days(settings().follow_up_days)
    nxt = logic.next_follow_up(getdate(doc.email_sent_on), cint(doc.follow_ups_sent), days)
    if not nxt:
        frappe.throw("All follow-ups were already sent.")
    doc.db_set({"status": "Following Up", "follow_ups_enabled": 1, "stop_reason": None,
                "next_follow_up_on": max(nxt, getdate(nowdate()))})
    return True


# ------------------------------------------------------- response tracking
def _visit_addresses(doc):
    emails = [p.email for p in doc.persons if p.email]
    return emails, logic.company_domains(emails, INTERNAL)


def _matched_opportunities(doc, since):
    emails, domains = _visit_addresses(doc)
    rows = []
    filters = {"creation": [">=", since]}
    if doc.customer:
        for r in frappe.get_all("Opportunity", filters=dict(filters, party_name=doc.customer),
                                fields=["name", "creation"], limit_page_length=5):
            rows.append({"matched": True, "date": r.creation, "name": r.name})
    for r in frappe.get_all("Opportunity", filters=filters, fields=["name", "creation", "contact_email"],
                            limit_page_length=500):
        email = (r.contact_email or "").lower()
        if email and (email in emails or logic.domain_of(email) in domains):
            rows.append({"matched": True, "date": r.creation, "name": r.name})
    return rows


def _received_since(doc, since):
    emails, domains = _visit_addresses(doc)
    if not emails:
        return []
    rows = frappe.get_all("Communication", filters={"sent_or_received": "Received", "communication_medium": "Email",
                                                    "communication_date": [">=", since]},
                          fields=["sender", "communication_date"], limit_page_length=2000)
    return [{"sender": r.sender, "date": r.communication_date} for r in rows
            if any(e in (r.sender or "").lower() for e in emails)
            or any(("@" + d) in (r.sender or "").lower() for d in domains)]


def _apply_response(doc, kind, opportunity=None):
    status = logic.status_after_response(kind, doc.status)
    values = {"status": status, "next_follow_up_on": None, "response_on": doc.response_on or now_datetime(),
              "stop_reason": "Inquiry received" if kind == "inquiry" else "Customer replied"}
    if opportunity and not doc.opportunity:
        values["opportunity"] = opportunity
    doc.db_set(values)
    owner = doc.owner if doc.owner != "Administrator" else None
    if owner and kind == "replied":
        _todo(owner, doc, f"{doc.organization_name} replied to your visit follow-up: read it and log the inquiry.")
    if doc.campaign:
        update_campaign_stats(doc.campaign)


def check_response(doc):
    """Stop follow-ups when the company replied or sent an inquiry. Returns the kind or None."""
    if not doc.email_sent_on:
        return None
    since = get_datetime(doc.email_sent_on)
    opps = _matched_opportunities(doc, since)
    emails, domains = _visit_addresses(doc)
    kind = logic.response_kind(emails, domains, since, _received_since(doc, since), opps)
    if kind:
        _apply_response(doc, kind, opps[0]["name"] if opps else None)
    return kind


def _visits_for(email, customer=None, statuses=("Following Up",)):
    """Visits (in the given statuses) of the company this address or customer belongs to."""
    import re

    m = re.search(r"[\w.+'-]+@[\w.-]+", (email or "").lower())
    email = m.group(0) if m else ""
    domain = logic.domain_of(email)
    parents = set()
    if email:
        parents |= set(frappe.get_all("Customer Visit Person", filters={"email": email, "parenttype": VISIT},
                                      pluck="parent", limit_page_length=0))
        if domain and domain not in logic.FREE_MAIL and domain not in INTERNAL:
            parents |= set(frappe.get_all("Customer Visit Person",
                                          filters={"email": ["like", f"%@{domain}"], "parenttype": VISIT},
                                          pluck="parent", limit_page_length=0))
    if customer:
        parents |= set(frappe.get_all(VISIT, filters={"customer": customer}, pluck="name", limit_page_length=0))
    if not parents:
        return []
    return frappe.get_all(VISIT, filters={"name": ["in", list(parents)], "status": ["in", list(statuses)]},
                          pluck="name", limit_page_length=0)


def on_communication(comm, method=None):
    """Communication after_insert: a received email from a visited company stops its follow-ups."""
    try:
        if comm.sent_or_received != "Received" or comm.communication_medium != "Email":
            return
        for name in _visits_for(comm.sender):
            _apply_response(frappe.get_doc(VISIT, name), "replied")
    except Exception:
        frappe.log_error(title="Marketing: incoming email check failed")


def on_opportunity_insert(opp, method=None):
    """Opportunity after_insert: an inquiry from a visited company is linked to the visit."""
    try:
        customer = opp.get("party_name") if opp.get("opportunity_from") == "Customer" else None
        for name in _visits_for(opp.get("contact_email"), customer, ("Following Up", "Replied", "Email Ready",
                                                                     "Follow-ups Done")):
            _apply_response(frappe.get_doc(VISIT, name), "inquiry", opp.name)
    except Exception:
        frappe.log_error(title="Marketing: new inquiry check failed")


# ----------------------------------------------------------------- follow-ups
def _todo(user, doc, text):
    if frappe.db.exists("ToDo", {"reference_type": doc.doctype, "reference_name": doc.name, "allocated_to": user,
                                 "status": "Open", "description": text}):
        return
    frappe.get_doc({"doctype": "ToDo", "allocated_to": user, "reference_type": doc.doctype,
                    "reference_name": doc.name, "description": text, "date": nowdate(),
                    "priority": "High"}).insert(ignore_permissions=True)


def _send_follow_up(doc, conf):
    days = logic.parse_days(conf.follow_up_days)
    number = cint(doc.follow_ups_sent) + 1
    template_no = min(number, 4)
    subject, body = _render(doc, conf, template_no)
    base = (doc.email_subject or subject).strip()
    subject = base if base.lower().startswith("re:") else f"Re: {base}"
    to, cc = logic.split_recipients([p.as_dict() for p in doc.persons])
    if not to:
        doc.db_set({"status": "Stopped", "stop_reason": "No email address", "next_follow_up_on": None})
        return
    reply_to = doc.email_communication if doc.email_communication and \
        frappe.db.exists("Communication", doc.email_communication) else None
    _send(doc, subject, body, to, cc, in_reply_to=reply_to, conf=conf)
    nxt = logic.next_follow_up(getdate(doc.email_sent_on), number, days)
    values = {"follow_ups_sent": number, "last_follow_up_on": now_datetime(), "next_follow_up_on": nxt}
    if not nxt:
        values.update(status="Follow-ups Done", stop_reason="All follow-ups sent - call the customer")
        owner = doc.owner if doc.owner != "Administrator" else None
        if owner:
            main = to[0]
            _todo(owner, doc, f"No response from {doc.organization_name} after {number} follow-ups: "
                              f"call {main} and ask for their requirements.")
    doc.db_set(values)


def send_follow_ups(force=False):
    """Hourly: at the configured hour (Mon-Sat) send the follow-ups that are due."""
    conf = settings()
    now = now_datetime()
    if not force and (now.weekday() == 6 or now.hour != cint(conf.send_hour or 10)):
        return {"skipped": True}
    if not conf.email_account:
        return {"skipped": "no email account"}
    today = getdate(nowdate())
    sent = 0
    for name in frappe.get_all(VISIT, filters={"status": "Following Up", "follow_ups_enabled": 1,
                                               "next_follow_up_on": ["<=", today]}, pluck="name",
                               limit_page_length=500):
        doc = frappe.get_doc(VISIT, name)
        try:
            if not logic.follow_up_due(today, getdate(doc.next_follow_up_on), doc.status,
                                       cint(doc.follow_ups_enabled)):
                continue
            if check_response(doc):
                continue
            _send_follow_up(doc, conf)
            sent += 1
            frappe.db.commit()
        except Exception:
            frappe.db.rollback()
            frappe.log_error(title=f"Marketing: follow-up for {name} failed")
    touched = set(frappe.get_all(VISIT, filters={"last_follow_up_on": [">=", today]}, pluck="campaign"))
    for campaign in touched:
        if campaign:
            update_campaign_stats(campaign)
    return {"sent": sent}


# --------------------------------------------------------- customer / inquiry
@frappe.whitelist()
def create_customer(visit):
    """New prospect -> Customer (group from the customer type), contacts linked."""
    doc = _visit(visit)
    if doc.customer:
        return doc.customer
    name = (doc.prospect_name or "").strip()
    if not name:
        frappe.throw("Type the prospect company name first.")
    existing = frappe.db.get_value("Customer", {"customer_name": name}, "name")
    if not existing:
        group = DEFAULT_GROUP.get(doc.customer_type or logic.OTHER)
        if not frappe.db.exists("Customer Group", group):
            group = frappe.db.get_single_value("Selling Settings", "customer_group") or "All Customer Groups"
        territory = frappe.db.get_single_value("Selling Settings", "territory") or "All Territories"
        cust = frappe.get_doc({"doctype": "Customer", "customer_name": name, "customer_type": "Company",
                               "customer_group": group, "territory": territory})
        cust.insert()
        existing = cust.name
    doc.customer = existing
    doc.save()
    return existing


@frappe.whitelist()
def create_opportunity(visit):
    """The customer gave a requirement during or after the visit: open the inquiry now."""
    doc = _visit(visit)
    if doc.opportunity:
        return doc.opportunity
    if not doc.customer:
        frappe.throw("Create the Customer first (button 'Create Customer').")
    to, _cc = logic.split_recipients([p.as_dict() for p in doc.persons])
    opp = frappe.get_doc({
        "doctype": "Opportunity", "opportunity_from": "Customer", "party_name": doc.customer,
        "company": doc.company, "transaction_date": nowdate(), "contact_email": to[0] if to else None,
        "title": f"Visit inquiry - {doc.organization_name}",
    })
    opp.insert()
    note = (f"<b>From customer visit {doc.name} on {format_date(doc.visit_date)}</b><br>"
            f"{doc.requirements or ''}<br>{doc.discussion or ''}")
    opp.add_comment("Comment", note)
    _apply_response(frappe.get_doc(VISIT, doc.name), "inquiry", opp.name)
    return opp.name


# ------------------------------------------------------------------ campaign
def _visit_rows(campaign):
    visits = frappe.get_all(VISIT, filters={"campaign": campaign},
                            fields=["name", "visit_date", "organization_name", "customer", "customer_type",
                                    "profile_book_given", "email_sent_on", "follow_ups_sent", "status",
                                    "opportunity", "next_follow_up_on", "next_action", "next_action_on"],
                            order_by="visit_date asc, creation asc", limit_page_length=2000)
    names = [v.name for v in visits]
    persons, projects = {}, {}
    if names:
        for r in frappe.get_all("Customer Visit Person", filters={"parent": ["in", names], "parenttype": VISIT},
                                fields=["parent", "full_name", "designation"], limit_page_length=10000):
            persons.setdefault(r.parent, []).append(r)
        for r in frappe.get_all("Customer Visit Project", filters={"parent": ["in", names], "parenttype": VISIT},
                                fields=["parent", "project_name", "end_client", "stage", "expected_rfq", "scope",
                                        "opportunity"], order_by="expected_rfq asc", limit_page_length=10000):
            projects.setdefault(r.parent, []).append(r)
    return visits, persons, projects


def update_campaign_stats(campaign):
    if not campaign or not frappe.db.exists(CAMPAIGN, campaign):
        return
    visits, persons, projects = _visit_rows(campaign)
    totals, _days = logic.campaign_stats([_stat_row(v, persons, projects) for v in visits])
    frappe.db.set_value(CAMPAIGN, campaign, {
        "total_visits": totals["visits"], "end_user_visits": totals["end_user"], "epc_visits": totals["epc"],
        "persons_met": totals["persons"], "emails_sent": totals["emails"], "follow_ups_sent": totals["followups"],
        "replies": totals["replied"], "inquiries": totals["inquiries"], "projects_found": totals["projects"],
    }, update_modified=False)


def _stat_row(v, persons, projects):
    return {"visit_date": getdate(v.visit_date) if v.visit_date else None, "customer_type": v.customer_type,
            "persons": len(persons.get(v.name, [])), "profile_given": v.profile_book_given,
            "email_sent": bool(v.email_sent_on), "followups": v.follow_ups_sent, "status": v.status,
            "opportunity": v.opportunity, "is_new": not v.customer, "projects": len(projects.get(v.name, []))}


def _link(doctype, name, label=None):
    route = doctype.lower().replace(" ", "-")
    return f'<a href="/app/{route}/{escape_html(name)}">{escape_html(label or name)}</a>'


@frappe.whitelist()
def campaign_dashboard(campaign):
    doc = frappe.get_doc(CAMPAIGN, campaign)
    doc.check_permission("read")
    visits, persons, projects = _visit_rows(campaign)
    totals, per_day = logic.campaign_stats([_stat_row(v, persons, projects) for v in visits])

    def card(label, value, sub=""):
        return (f'<div style="flex:1;min-width:120px;border:1px solid var(--border-color);border-radius:8px;'
                f'padding:10px 12px"><div style="font-size:11px;color:var(--text-muted)">{label}</div>'
                f'<div style="font-size:22px;font-weight:600">{value}</div>'
                f'<div style="font-size:11px;color:var(--text-muted)">{sub}</div></div>')

    target_v = f"of {doc.target_visits} target" if doc.target_visits else ""
    target_i = f"of {doc.target_inquiries} target" if doc.target_inquiries else ""
    html = ['<div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px">',
            card("Visits", totals["visits"], target_v),
            card("End Users / EPCs", f'{totals["end_user"]} / {totals["epc"]}', f'{totals["new"]} new companies'),
            card("Key Persons Met", totals["persons"]),
            card("Thank-you Emails", totals["emails"], f'{totals["followups"]} follow-ups sent'),
            card("Replies", totals["replied"]),
            card("Inquiries", totals["inquiries"], target_i or f'{totals["conversion"]}% of visits'),
            card("EPC Projects", totals["projects"]), "</div>"]
    if per_day:
        html.append('<table class="table table-bordered table-sm" style="font-size:12px"><tr>'
                    '<th>Day</th><th>Visits</th><th>Persons</th><th>Emails</th><th>Inquiries</th></tr>')
        for d in per_day:
            html.append(f'<tr><td>{format_date(d["day"]) if d["day"] else "-"}</td><td>{d["visits"]}</td>'
                        f'<td>{d["persons"]}</td><td>{d["emails"]}</td><td>{d["inquiries"]}</td></tr>')
        html.append("</table>")
    pending = [v for v in visits if not v.email_sent_on]
    if pending:
        html.append(f'<div style="color:var(--red-600);margin:6px 0"><b>{len(pending)} visit(s) still waiting '
                    'for the thank-you email:</b> ' + ", ".join(_link(VISIT, v.name, v.organization_name)
                                                               for v in pending) + "</div>")
    if visits:
        html.append('<table class="table table-bordered table-sm" style="font-size:12px"><tr><th>Date</th>'
                    '<th>Company</th><th>Type</th><th>Persons Met</th><th>Status</th><th>Next Follow-up</th>'
                    '<th>Inquiry</th><th>Next Action</th></tr>')
        for v in visits:
            met = ", ".join(escape_html(p.full_name) + (f" ({escape_html(p.designation)})" if p.designation else "")
                            for p in persons.get(v.name, []))
            html.append(
                f'<tr><td>{format_date(v.visit_date)}</td><td>{_link(VISIT, v.name, v.organization_name)}</td>'
                f'<td>{escape_html(v.customer_type or "")}</td><td>{met}</td><td>{escape_html(v.status)}</td>'
                f'<td>{format_date(v.next_follow_up_on) if v.next_follow_up_on else ""}</td>'
                f'<td>{_link("Opportunity", v.opportunity) if v.opportunity else ""}</td>'
                f'<td>{escape_html(v.next_action or "")}'
                f'{" - " + format_date(v.next_action_on) if v.next_action_on else ""}</td></tr>')
        html.append("</table>")
    rows = [(v, p) for v in visits for p in projects.get(v.name, [])]
    if rows:
        html.append('<h5 style="margin-top:14px">EPC Project Pipeline</h5><table class="table table-bordered '
                    'table-sm" style="font-size:12px"><tr><th>Project</th><th>EPC</th><th>End Client</th>'
                    '<th>Stage</th><th>Expected RFQ</th><th>Our Scope</th><th>Inquiry</th></tr>')
        for v, p in sorted(rows, key=lambda r: (r[1].expected_rfq is None, r[1].expected_rfq or "")):
            html.append(f'<tr><td>{escape_html(p.project_name)}</td><td>{_link(VISIT, v.name, v.organization_name)}'
                        f'</td><td>{escape_html(p.end_client or "")}</td><td>{escape_html(p.stage or "")}</td>'
                        f'<td>{format_date(p.expected_rfq) if p.expected_rfq else ""}</td>'
                        f'<td>{escape_html(p.scope or "")}</td>'
                        f'<td>{_link("Opportunity", p.opportunity) if p.opportunity else ""}</td></tr>')
        html.append("</table>")
    if not visits:
        html.append('<p class="text-muted">No visits yet. Use "Add Visit Report" after each meeting.</p>')
    return "".join(html)


# ------------------------------------------------------------------ bulletin
def bulletin_validate(doc, method=None):
    conf = settings()
    doc.company = doc.company or conf.company
    doc.subject = (doc.subject or "").strip() or doc.title
    doc.cta_email = doc.cta_email or conf.rfq_email
    if doc.audience == "Campaign Contacts" and not doc.campaign:
        frappe.throw("Choose the Campaign whose contacts should receive this bulletin.")
    if doc.audience == "Selected Customers" and not doc.customers:
        frappe.throw("Add the customers in 'Selected Customers'.")


def _secret():
    from frappe.utils.password import get_encryption_key
    return get_encryption_key()


def unsubscribe_url(email):
    token = logic.unsubscribe_token(_secret(), email)
    return get_url(f"/api/method/ipsol_comms.services.marketing.unsubscribe?e={quote(email)}&k={token}")


def _bulletin_data(doc, greeting=None, email=None):
    conf = settings()
    return {"brand": brand(doc.company).upper(), "title": doc.title, "intro": doc.intro or "",
            "stock": [s.as_dict() for s in doc.stock_items], "news": doc.principal_news or "",
            "success": doc.success_story or "", "tip": doc.tech_tip or "", "cta_email": doc.cta_email,
            "cta_text": doc.cta_text, "address": conf.company_address or "", "greeting": greeting,
            "unsubscribe_url": unsubscribe_url(email) if email else ""}


def _bulletin_body(doc, recipient=None):
    greeting = f"Dear {recipient.first_name}" if recipient and recipient.first_name else "Dear Valued Customer"
    body = logic.bulletin_html(_bulletin_data(doc, greeting, recipient.email if recipient else None))
    signature = _signature()
    return f"{body}<div style='max-width:680px;margin:0 auto'>{signature}</div>" if signature else body


@frappe.whitelist()
def preview_bulletin(bulletin):
    doc = frappe.get_doc(BULLETIN, bulletin)
    doc.check_permission("read")
    return _bulletin_body(doc)


def _customer_types():
    groups = {g.name: g.parent_customer_group for g in
              frappe.get_all("Customer Group", fields=["name", "parent_customer_group"], limit_page_length=1000)}
    return {c.name: logic.customer_type(c.customer_group, groups.get(c.customer_group))
            for c in frappe.get_all("Customer", filters={"disabled": 0}, fields=["name", "customer_group"],
                                    limit_page_length=100000)}


def bulletin_audience(doc):
    """Recipient rows for the bulletin's audience (deduplicated, opted-out removed)."""
    rows = []
    if doc.audience == "Campaign Contacts":
        visits = frappe.get_all(VISIT, filters={"campaign": doc.campaign}, fields=["name", "customer"],
                                limit_page_length=5000)
        cust = {v.name: v.customer for v in visits}
        for p in frappe.get_all("Customer Visit Person", filters={"parent": ["in", list(cust) or [""]],
                                                                 "parenttype": VISIT, "send_email": 1},
                                fields=["parent", "email", "full_name", "contact"], limit_page_length=20000):
            rows.append({"email": p.email, "first_name": p.full_name, "contact": p.contact,
                         "customer": cust.get(p.parent)})
    else:
        types = _customer_types()
        wanted = None
        if doc.audience == "Selected Customers":
            wanted = {c.customer for c in doc.customers}
        links = frappe.get_all("Dynamic Link", filters={"parenttype": "Contact", "link_doctype": "Customer"},
                               fields=["parent", "link_name"], limit_page_length=100000)
        by_contact = {}
        for link in links:
            if link.link_name not in types:
                continue
            if wanted is not None and link.link_name not in wanted:
                continue
            if not logic.audience_match(doc.audience, types[link.link_name]):
                continue
            by_contact.setdefault(link.parent, link.link_name)
        if by_contact:
            for c in frappe.get_all("Contact", filters={"name": ["in", list(by_contact)]},
                                    fields=["name", "email_id", "first_name", "unsubscribed"],
                                    limit_page_length=100000):
                if c.email_id and not cint(c.unsubscribed):
                    rows.append({"email": c.email_id, "first_name": c.first_name, "contact": c.name,
                                 "customer": by_contact[c.name]})
    opted = frappe.get_all("Contact", filters={"unsubscribed": 1}, pluck="email_id", limit_page_length=100000)
    return logic.dedupe_recipients(rows, opted_out=[e for e in opted if e], internal_domains=INTERNAL)


@frappe.whitelist()
def count_audience(bulletin):
    doc = frappe.get_doc(BULLETIN, bulletin)
    doc.check_permission("read")
    return len(bulletin_audience(doc))


@frappe.whitelist()
def send_test(bulletin, email=None):
    doc = frappe.get_doc(BULLETIN, bulletin)
    doc.check_permission("write")
    to = email or frappe.db.get_value("User", frappe.session.user, "email") or _sender()
    row = frappe._dict(email=to, first_name=frappe.db.get_value("User", frappe.session.user, "first_name"))
    _send(doc, f"[TEST] {doc.subject or doc.title}", _bulletin_body(doc, row), [to])
    return to


@frappe.whitelist()
def start_sending(bulletin):
    """Fill the recipient list and start sending (a few per 5 minutes, within the hourly limit)."""
    doc = frappe.get_doc(BULLETIN, bulletin)
    doc.check_permission("write")
    if doc.status != "Draft":
        frappe.throw(f"This bulletin is already {doc.status}.")
    rows = bulletin_audience(doc)
    if not rows:
        frappe.throw("No recipients found for this audience.")
    doc.set("recipients", [])
    for r in rows:
        doc.append("recipients", {"email": r["email"], "first_name": r.get("first_name"),
                                  "customer": r.get("customer"), "contact": r.get("contact"),
                                  "status": "Pending"})
    doc.status = "Sending"
    doc.recipient_count = len(rows)
    doc.sent_count = 0
    doc.sent_on = now_datetime()
    doc.save()
    return len(rows)


def send_bulletins():
    """Every 5 minutes, Mon-Sat 9:00-18:00: send the next few bulletin emails."""
    now = now_datetime()
    if now.weekday() == 6 or not 9 <= now.hour < 18:
        return {"skipped": True}
    conf = settings()
    if not conf.email_account:
        return {"skipped": "no email account"}
    names = frappe.get_all(BULLETIN, filters={"status": "Sending"}, pluck="name", order_by="sent_on asc")
    if not names:
        return {"sent": 0}
    hour_ago = frappe.utils.add_to_date(now, hours=-1)
    sent_last_hour = frappe.db.count("Marketing Bulletin Recipient", {"status": "Sent", "sent_on": [">=", hour_ago]})
    allowance = logic.per_run_allowance(conf.bulletin_hourly_limit or 40, sent_last_hour)
    sent = 0
    for name in names:
        doc = frappe.get_doc(BULLETIN, name)
        for row in doc.recipients:
            if sent >= allowance:
                break
            if row.status != "Pending":
                continue
            try:
                if frappe.db.get_value("Contact", row.contact, "unsubscribed") if row.contact else 0:
                    row.db_set("status", "Skipped")
                    continue
                comm = _send(doc, doc.subject or doc.title, _bulletin_body(doc, row), [row.email], conf=conf)
                row.db_set({"status": "Sent", "sent_on": now_datetime(), "communication": comm})
                sent += 1
                frappe.db.commit()
            except Exception:
                frappe.db.rollback()
                row.db_set({"status": "Error", "error": frappe.get_traceback()[-500:]})
                frappe.db.commit()
        done = frappe.db.count("Marketing Bulletin Recipient", {"parent": name, "parenttype": BULLETIN,
                                                                "status": "Sent"})
        left = frappe.db.count("Marketing Bulletin Recipient", {"parent": name, "parenttype": BULLETIN,
                                                                "status": "Pending"})
        values = {"sent_count": done}
        if not left:
            values["status"] = "Sent"
        frappe.db.set_value(BULLETIN, name, values, update_modified=False)
        if sent >= allowance:
            break
    return {"sent": sent}


@frappe.whitelist(allow_guest=True, methods=["GET"])
def unsubscribe(e=None, k=None):
    """Link in every bulletin: stop bulletins to this address (all its contacts)."""
    email = (e or "").strip().lower()
    if not email or not logic.valid_token(_secret(), email, k):
        frappe.respond_as_web_page("Link not valid", "This unsubscribe link is not valid.", http_status_code=400)
        return
    for name in frappe.get_all("Contact Email", filters={"email_id": email, "parenttype": "Contact"},
                               pluck="parent", ignore_permissions=True):
        frappe.db.set_value("Contact", name, "unsubscribed", 1, update_modified=False)
    frappe.db.commit()
    frappe.respond_as_web_page("Unsubscribed", f"{escape_html(email)} will not receive our updates any more. "
                                               "To quote your requirements, simply reply to any of our emails.",
                               indicator_color="green")


@frappe.whitelist()
def run_follow_ups_now():
    """Marketing Settings button: send the follow-ups that are due today without waiting for the hour."""
    frappe.only_for(("System Manager", "Sales Manager"))
    return send_follow_ups(force=True)
