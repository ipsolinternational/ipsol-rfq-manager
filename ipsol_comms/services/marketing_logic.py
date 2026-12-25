"""Marketing campaign rules with no frappe import (unit-tested).

Customer Visit -> same-day thank-you email (one-click approval) -> automatic
follow-ups on day 3 / 7 / 14 / 30 until the customer replies or sends an
inquiry -> call to-do. Two customer types get different wording:

* EPC       - works on upcoming projects: ask for bid packages, MRs, vendor
              enlistment and principal approvals; follow up per project.
* End User  - runs a plant day to day: ask for spares / consumables lists,
              min-stock items and shutdown needs; offer ready stock.
"""

import hashlib
import hmac
import html
import re
from datetime import date, timedelta

EPC = "EPC"
END_USER = "End User"
TRADER = "Trader"
OTHER = "Other"
CUSTOMER_TYPES = (END_USER, EPC, TRADER, OTHER)

# Customer Group parents (the existing tree) -> customer type.
GROUP_TYPE = {
    "EPC & Engineering Contractors": EPC,
    "Industrial End Users": END_USER,
    "Government & Public Sector": END_USER,
    "Services & Institutional Buyers": END_USER,
    "Industrial Traders & Distributors": TRADER,
}

DEFAULT_FOLLOW_UP_DAYS = (3, 7, 14, 30)

VISIT_STATUSES = (
    "Draft Report",
    "Email Ready",
    "Following Up",
    "Replied",
    "Inquiry Received",
    "Follow-ups Done",
    "Stopped",
)
ACTIVE = ("Following Up",)
FINAL = ("Replied", "Inquiry Received", "Follow-ups Done", "Stopped")

PROJECT_STAGES = ("FEED / Planning", "Bidding", "Awarded", "Execution", "Completed", "On Hold")

FREE_MAIL = {
    "gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com", "icloud.com", "aol.com",
    "msn.com", "126.com", "163.com", "qq.com", "yandex.com", "proton.me", "protonmail.com",
}


# ------------------------------------------------------------- classification
def customer_type(group, parent=None):
    """Type from the customer's group (or its parent group)."""
    for name in (group, parent):
        if name in GROUP_TYPE:
            return GROUP_TYPE[name]
    text = f"{group or ''} {parent or ''}".lower()
    if "epc" in text or "contractor" in text:
        return EPC
    if "trader" in text or "distributor" in text or "stockist" in text:
        return TRADER
    if group or parent:
        return END_USER
    return OTHER


def domain_of(email):
    email = (email or "").strip().lower()
    return email.rsplit("@", 1)[-1] if "@" in email else ""


def company_domains(emails, internal=()):
    """Business domains of the people met (free-mail and our own domains excluded)."""
    skip = FREE_MAIL | {d.lower() for d in internal}
    return sorted({d for d in (domain_of(e) for e in emails) if d and d not in skip})


def split_recipients(persons):
    """persons: dicts with email, send_email, is_primary. -> (to, cc).
    Primary persons go in To; if none is marked primary the first one is."""
    chosen = [p for p in persons if (p.get("email") or "").strip() and int(p.get("send_email", 1) or 0)]
    if not chosen:
        return [], []
    to = [p["email"].strip().lower() for p in chosen if int(p.get("is_primary") or 0)]
    if not to:
        to = [chosen[0]["email"].strip().lower()]
    cc = []
    for p in chosen:
        e = p["email"].strip().lower()
        if e not in to and e not in cc:
            cc.append(e)
    return to, cc


def greeting(persons):
    """'Dear Mr. Ali and Mr. Khan' style greeting from the To persons."""
    names = []
    for p in persons:
        name = (p.get("full_name") or "").strip()
        if name and int(p.get("send_email", 1) or 0) and (p.get("email") or "").strip():
            names.append(name)
    primary = [p.get("full_name").strip() for p in persons
               if int(p.get("is_primary") or 0) and (p.get("full_name") or "").strip()]
    names = primary or names[:2]
    if not names:
        return "Dear Sir / Madam"
    if len(names) == 1:
        return f"Dear {names[0]}"
    return "Dear " + ", ".join(names[:-1]) + " and " + names[-1]


# ---------------------------------------------------------------- follow-ups
def parse_days(text):
    """'3, 7, 14, 30' -> (3, 7, 14, 30); invalid input gives the default."""
    try:
        days = tuple(sorted({int(x) for x in re.split(r"[,\s;]+", str(text or "")) if x.strip()}))
    except ValueError:
        days = ()
    days = tuple(d for d in days if 0 < d <= 365)
    return days or DEFAULT_FOLLOW_UP_DAYS


def next_follow_up(sent_on, stage, days=DEFAULT_FOLLOW_UP_DAYS):
    """Date of follow-up number stage+1 (stage = follow-ups already sent), or None when done."""
    if not sent_on or stage >= len(days):
        return None
    return sent_on + timedelta(days=days[stage])


def follow_up_due(today, next_on, status, enabled=True):
    return bool(enabled) and status in ACTIVE and next_on is not None and next_on <= today


def response_kind(visit_emails, visit_domains, since, communications, opportunities):
    """What came back since the thank-you email.

    communications: dicts sender, date (received only); opportunities: dicts
    with matched=True when it belongs to the visited company, date.
    Returns 'inquiry', 'replied' or None.
    """
    for opp in opportunities:
        if opp.get("matched") and (since is None or opp.get("date") is None or opp["date"] >= since):
            return "inquiry"
    emails = {e.lower() for e in visit_emails if e}
    domains = {d.lower() for d in visit_domains if d}
    for comm in communications:
        sender = (comm.get("sender") or "").strip().lower()
        m = re.search(r"[\w.+'-]+@[\w.-]+", sender)
        sender = m.group(0) if m else sender
        when = comm.get("date")
        if since is not None and when is not None and when < since:
            continue
        if sender in emails or domain_of(sender) in domains:
            return "replied"
    return None


def status_after_response(kind, current):
    if kind == "inquiry":
        return "Inquiry Received"
    if kind == "replied" and current not in ("Inquiry Received",):
        return "Replied"
    return current


# ---------------------------------------------------------------- bulletin
def dedupe_recipients(rows, opted_out=(), internal_domains=()):
    """rows: dicts email, contact, customer, first_name, customer_type.
    One row per address; opted-out, invalid and internal addresses dropped."""
    out, seen = [], set()
    blocked = {e.lower() for e in opted_out}
    internal = {d.lower() for d in internal_domains}
    for row in rows:
        email = (row.get("email") or "").strip().lower()
        if not re.fullmatch(r"[\w.+'-]+@[\w-]+(\.[\w-]+)+", email):
            continue
        if email in seen or email in blocked or domain_of(email) in internal:
            continue
        seen.add(email)
        out.append(dict(row, email=email))
    return out


def audience_match(audience, ctype):
    if audience in ("End Users", END_USER):
        return ctype == END_USER
    if audience in ("EPCs", EPC):
        return ctype == EPC
    return True


def unsubscribe_token(secret, email):
    return hmac.new(str(secret).encode(), (email or "").strip().lower().encode(),
                    hashlib.sha256).hexdigest()[:24]


def valid_token(secret, email, token):
    return hmac.compare_digest(unsubscribe_token(secret, email), str(token or ""))


def per_run_allowance(hourly_limit, sent_last_hour, runs_per_hour=12):
    """How many bulletin emails one 5-minute run may send."""
    hourly_limit = max(0, int(hourly_limit or 0))
    room = max(0, hourly_limit - int(sent_last_hour or 0))
    per_run = max(1, -(-hourly_limit // runs_per_hour)) if hourly_limit else 0
    return min(room, per_run)


def _e(text):
    return html.escape(str(text or ""))


def bulletin_html(data):
    """The bulletin email body (inline styles, works in Outlook / Gmail).

    data: brand, title, intro, stock (list of dicts item, specification, qty,
    delivery), news, success, tip, cta_email, cta_text, address,
    greeting, unsubscribe_url. intro / news / success / tip are trusted HTML
    written by the team in the bulletin form."""
    navy, orange, grey = "#192d66", "#ee812b", "#555555"
    parts = [f'<div style="font-family:Segoe UI,Arial,sans-serif;max-width:680px;margin:0 auto;color:#222">',
             f'<div style="background:{navy};color:#fff;padding:18px 22px">'
             f'<div style="font-size:12px;letter-spacing:1px;opacity:.8">{_e(data.get("brand"))}</div>'
             f'<div style="font-size:22px;font-weight:600;margin-top:4px">{_e(data.get("title"))}</div></div>',
             '<div style="padding:18px 22px">']
    if data.get("greeting"):
        parts.append(f'<p>{_e(data["greeting"])},</p>')
    if data.get("intro"):
        parts.append(f'<div>{data["intro"]}</div>')
    stock = [s for s in data.get("stock") or [] if (s.get("item") or "").strip()]
    if stock:
        parts.append(f'<h3 style="color:{navy};border-bottom:2px solid {orange};padding-bottom:4px">'
                     'Ready Stock &amp; Fast Delivery</h3>'
                     '<table style="border-collapse:collapse;width:100%;font-size:13px">'
                     f'<tr style="background:#f2f4f8;color:{navy}">'
                     '<th style="text-align:left;padding:6px;border:1px solid #dde">Item</th>'
                     '<th style="text-align:left;padding:6px;border:1px solid #dde">Specification</th>'
                     '<th style="text-align:left;padding:6px;border:1px solid #dde">Qty</th>'
                     '<th style="text-align:left;padding:6px;border:1px solid #dde">Delivery</th></tr>')
        for s in stock:
            parts.append('<tr>' + "".join(
                f'<td style="padding:6px;border:1px solid #dde">{_e(s.get(k))}</td>'
                for k in ("item", "specification", "qty", "delivery")) + '</tr>')
        parts.append('</table>')
    for key, heading in (("news", "News from our Principals"), ("success", "Recent Supply"),
                         ("tip", "Technical Tip")):
        if data.get(key):
            parts.append(f'<h3 style="color:{navy};border-bottom:2px solid {orange};padding-bottom:4px">'
                         f'{heading}</h3><div>{data[key]}</div>')
    cta_email = data.get("cta_email") or ""
    if cta_email:
        subject = _e("RFQ - " + str(data.get("title") or ""))
        parts.append(
            '<div style="text-align:center;margin:26px 0">'
            f'<a href="mailto:{_e(cta_email)}?subject={subject}" style="background:{orange};color:#fff;'
            'padding:12px 26px;border-radius:4px;text-decoration:none;font-weight:600;display:inline-block">'
            f'{_e(data.get("cta_text") or "Send us your RFQ")}</a>'
            f'<div style="font-size:12px;color:{grey};margin-top:8px">or simply reply to this email with your '
            'requirement / spares list</div></div>')
    parts.append('</div>')
    footer = [f'<div style="padding:12px 22px;font-size:11px;color:{grey};border-top:1px solid #eee">']
    if data.get("address"):
        footer.append(f'<div>{_e(data["address"])}</div>')
    if data.get("unsubscribe_url"):
        footer.append(f'<div style="margin-top:6px">You receive this update because you are in contact with us. '
                      f'<a href="{_e(data["unsubscribe_url"])}" style="color:{grey}">Unsubscribe</a></div>')
    footer.append('</div></div>')
    return "".join(parts + footer)


# ---------------------------------------------------------------- dashboard
def campaign_stats(visits):
    """visits: dicts visit_date (date), customer_type, persons (int), profile_given,
    email_sent (bool), followups (int), status, opportunity, is_new.
    Returns totals and a per-day breakdown."""
    totals = {"visits": 0, "end_user": 0, "epc": 0, "other": 0, "new": 0, "existing": 0, "persons": 0,
              "profiles": 0, "emails": 0, "followups": 0, "replied": 0, "inquiries": 0, "projects": 0}
    days = {}
    for v in visits:
        totals["visits"] += 1
        ctype = v.get("customer_type")
        totals["epc" if ctype == EPC else "end_user" if ctype == END_USER else "other"] += 1
        totals["new" if v.get("is_new") else "existing"] += 1
        totals["persons"] += int(v.get("persons") or 0)
        totals["profiles"] += 1 if v.get("profile_given") else 0
        totals["emails"] += 1 if v.get("email_sent") else 0
        totals["followups"] += int(v.get("followups") or 0)
        totals["projects"] += int(v.get("projects") or 0)
        if v.get("status") == "Replied":
            totals["replied"] += 1
        if v.get("status") == "Inquiry Received" or v.get("opportunity"):
            totals["inquiries"] += 1
        d = v.get("visit_date")
        day = days.setdefault(d, {"visits": 0, "persons": 0, "emails": 0, "inquiries": 0})
        day["visits"] += 1
        day["persons"] += int(v.get("persons") or 0)
        day["emails"] += 1 if v.get("email_sent") else 0
        day["inquiries"] += 1 if (v.get("status") == "Inquiry Received" or v.get("opportunity")) else 0
    totals["conversion"] = round(100.0 * totals["inquiries"] / totals["visits"], 1) if totals["visits"] else 0.0
    per_day = [dict(day=d, **days[d]) for d in sorted(days, key=lambda x: x or date.min)]
    return totals, per_day
