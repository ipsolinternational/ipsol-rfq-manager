"""Activity and results per caller for a date range, plus the pipeline now."""

import frappe
from frappe.utils import add_days, getdate

NO_CONTACT = ("No Answer", "Wrong Number", "Gatekeeper - Call Again")


def execute(filters=None):
    filters = frappe._dict(filters or {})
    start = getdate(filters.from_date)
    end = add_days(getdate(filters.to_date), 1)
    columns = [
        {"fieldname": "caller", "label": "Caller", "fieldtype": "Link", "options": "User", "width": 180},
        {"fieldname": "companies", "label": "Companies Assigned", "fieldtype": "Int", "width": 110},
        {"fieldname": "intro", "label": "Intro Emails", "fieldtype": "Int", "width": 95},
        {"fieldname": "visit_email", "label": "Visit Emails", "fieldtype": "Int", "width": 95},
        {"fieldname": "replies", "label": "Replies", "fieldtype": "Int", "width": 80},
        {"fieldname": "calls", "label": "Calls Logged", "fieldtype": "Int", "width": 95},
        {"fieldname": "connected", "label": "Calls Connected", "fieldtype": "Int", "width": 105},
        {"fieldname": "visits", "label": "Visits Booked", "fieldtype": "Int", "width": 95},
        {"fieldname": "profiles", "label": "Profiles Shared", "fieldtype": "Int", "width": 100},
        {"fieldname": "prequalified", "label": "Prequalified", "fieldtype": "Int", "width": 95},
        {"fieldname": "inquiries", "label": "Inquiries", "fieldtype": "Int", "width": 85},
        {"fieldname": "opportunities", "label": "Opportunities", "fieldtype": "Int", "width": 100},
        {"fieldname": "calls_due", "label": "Calls Due Now", "fieldtype": "Int", "width": 100},
    ]
    accounts = frappe.get_all("Outreach Account", fields=[
        "caller", "intro_sent_on", "visit_sent_on", "replied_on", "visit_on", "profile_shared_on",
        "prequalified_on", "inquiry_on", "status", "next_call_on", "modified", "opportunity"], limit=100000)
    calls = frappe.db.sql("""select caller, outcome from `tabIPSOL Outreach Call`
        where call_time >= %s and call_time < %s""", (start, end), as_dict=True)
    rows = {}

    def row(user):
        return rows.setdefault(user or "(not assigned)", dict.fromkeys(
            [c["fieldname"] for c in columns[1:]], 0))

    def within(value):
        return value and start <= getdate(value) < getdate(end)

    today = getdate()
    for a in accounts:
        r = row(a.caller)
        r["companies"] += 1
        r["intro"] += 1 if within(a.intro_sent_on) else 0
        r["visit_email"] += 1 if within(a.visit_sent_on) else 0
        r["replies"] += 1 if within(a.replied_on) else 0
        r["visits"] += 1 if within(a.visit_on) else 0
        r["profiles"] += 1 if within(a.profile_shared_on) else 0
        r["prequalified"] += 1 if within(a.prequalified_on) else 0
        r["inquiries"] += 1 if within(a.inquiry_on) else 0
        r["opportunities"] += 1 if a.opportunity and within(a.modified) else 0
        if a.next_call_on and getdate(a.next_call_on) <= today and a.status not in (
                "Not Interested", "Not a Fit", "Unsubscribed", "Bounced", "Opportunity Created"):
            r["calls_due"] += 1
    for c in calls:
        r = row(c.caller)
        r["calls"] += 1
        r["connected"] += 0 if c.outcome in NO_CONTACT else 1
    data = [dict(caller=k, **v) for k, v in sorted(rows.items())]
    pipeline = frappe.db.sql("select status, count(*) from `tabOutreach Account` group by status", as_list=True)
    chart = {"data": {"labels": [p[0] for p in pipeline], "datasets": [{"name": "Companies",
                                                                          "values": [p[1] for p in pipeline]}]},
             "type": "bar"}
    return columns, data, None, chart
