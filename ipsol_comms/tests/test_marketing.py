import json
from datetime import date, datetime
from pathlib import Path

from ipsol_comms.services import marketing_logic as logic

ROOT = Path(__file__).resolve().parents[1]
DT = ROOT / "ipsol_comms" / "doctype"


def test_customer_type_from_existing_group_tree():
    assert logic.customer_type("EPC & Turnkey Contractors", "EPC & Engineering Contractors") == logic.EPC
    assert logic.customer_type("Fertilizer Plants", "Industrial End Users") == logic.END_USER
    assert logic.customer_type("Industrial Stockists & Wholesalers", "Industrial Traders & Distributors") \
        == logic.TRADER
    assert logic.customer_type("Mechanical & Piping Contractors", None) == logic.EPC
    assert logic.customer_type(None, None) == logic.OTHER


def test_recipients_and_greeting():
    persons = [{"full_name": "Mateen Hassan", "email": "Mateen@Descon.com", "send_email": 1, "is_primary": 0},
               {"full_name": "Abdul Hanan", "email": "abdul@descon.com", "send_email": 1, "is_primary": 1},
               {"full_name": "No Mail", "email": "", "send_email": 1},
               {"full_name": "Skip", "email": "skip@descon.com", "send_email": 0}]
    to, cc = logic.split_recipients(persons)
    assert to == ["abdul@descon.com"] and cc == ["mateen@descon.com"]
    assert logic.greeting(persons) == "Dear Abdul Hanan"
    persons[1]["is_primary"] = 0
    assert logic.split_recipients(persons)[0] == ["mateen@descon.com"]
    assert logic.greeting(persons) == "Dear Mateen Hassan and Abdul Hanan"
    assert logic.greeting([]) == "Dear Sir / Madam"


def test_follow_up_schedule():
    assert logic.parse_days("3, 7,14 ;30") == (3, 7, 14, 30)
    assert logic.parse_days("x") == logic.DEFAULT_FOLLOW_UP_DAYS
    sent = date(2026, 12, 15)
    assert logic.next_follow_up(sent, 0) == date(2026, 12, 18)
    assert logic.next_follow_up(sent, 3) == date(2027, 1, 14)
    assert logic.next_follow_up(sent, 4) is None
    assert logic.follow_up_due(date(2026, 12, 18), date(2026, 12, 18), "Following Up")
    assert not logic.follow_up_due(date(2026, 12, 17), date(2026, 12, 18), "Following Up")
    assert not logic.follow_up_due(date(2026, 12, 20), date(2026, 12, 18), "Replied")
    assert not logic.follow_up_due(date(2026, 12, 20), date(2026, 12, 18), "Following Up", enabled=False)


def test_response_stops_follow_ups():
    since = datetime(2026, 12, 15, 17, 0)
    emails = ["abdul@descon.com"]
    domains = logic.company_domains(["abdul@descon.com", "x@gmail.com", "me@ipsol-intl.com"],
                                    internal=["ipsol-intl.com"])
    assert domains == ["descon.com"]
    old = [{"sender": "abdul@descon.com", "date": datetime(2026, 12, 14)}]
    assert logic.response_kind(emails, domains, since, old, []) is None
    colleague = [{"sender": "Other Person <other@descon.com>", "date": datetime(2026, 12, 16)}]
    assert logic.response_kind(emails, domains, since, colleague, []) == "replied"
    gmail = [{"sender": "someone@gmail.com", "date": datetime(2026, 12, 16)}]
    assert logic.response_kind(emails, domains, since, gmail, []) is None
    opp = [{"matched": True, "date": datetime(2026, 12, 16)}]
    assert logic.response_kind(emails, domains, since, colleague, opp) == "inquiry"
    assert logic.status_after_response("replied", "Inquiry Received") == "Inquiry Received"
    assert logic.status_after_response("inquiry", "Replied") == "Inquiry Received"


def test_bulletin_recipients_and_unsubscribe():
    rows = [{"email": "A@ffc.com.pk"}, {"email": "a@ffc.com.pk"}, {"email": "bad"},
            {"email": "me@ipsol-intl.com"}, {"email": "out@descon.com"}, {"email": "ok@descon.com"}]
    got = logic.dedupe_recipients(rows, opted_out=["OUT@descon.com"], internal_domains=["ipsol-intl.com"])
    assert [r["email"] for r in got] == ["a@ffc.com.pk", "ok@descon.com"]
    token = logic.unsubscribe_token("s3cret", "A@ffc.com.pk")
    assert logic.valid_token("s3cret", "a@ffc.com.pk", token)
    assert not logic.valid_token("other", "a@ffc.com.pk", token)
    assert logic.audience_match("EPCs", logic.EPC) and not logic.audience_match("EPCs", logic.END_USER)
    assert logic.audience_match("All Customer Contacts", logic.TRADER)
    assert logic.per_run_allowance(40, 0) == 4
    assert logic.per_run_allowance(40, 38) == 2
    assert logic.per_run_allowance(40, 45) == 0


def test_bulletin_html_escapes_stock_and_has_cta():
    html = logic.bulletin_html({"brand": "IPSOL", "title": "December Update", "greeting": "Dear Ali",
                                "stock": [{"item": "Gate valve <2\">", "specification": "A105", "qty": "10",
                                           "delivery": "Ex-stock"}, {"item": ""}],
                                "news": "<p>JC Valves news</p>", "cta_email": "sales@ipsol-intl.com",
                                "cta_text": "Send your RFQ", "unsubscribe_url": "https://x/u?e=a"})
    assert "Gate valve &lt;2&quot;&gt;" in html and "Ready Stock" in html
    assert "mailto:sales@ipsol-intl.com" in html and "Unsubscribe" in html
    assert html.count("<tr>") == 1          # empty stock row skipped


def test_campaign_stats():
    visits = [
        {"visit_date": date(2026, 12, 15), "customer_type": "EPC", "persons": 3, "profile_given": 1,
         "email_sent": True, "followups": 1, "status": "Following Up", "projects": 2},
        {"visit_date": date(2026, 12, 15), "customer_type": "End User", "persons": 2, "profile_given": 1,
         "email_sent": True, "followups": 0, "status": "Inquiry Received", "opportunity": "CRM-OPP-1",
         "is_new": 1},
        {"visit_date": date(2026, 12, 16), "customer_type": "End User", "persons": 1, "status": "Draft Report"},
    ]
    totals, per_day = logic.campaign_stats(visits)
    assert totals["visits"] == 3 and totals["epc"] == 1 and totals["end_user"] == 2
    assert totals["persons"] == 6 and totals["emails"] == 2 and totals["inquiries"] == 1
    assert totals["new"] == 1 and totals["projects"] == 2 and totals["conversion"] == 33.3
    assert [d["visits"] for d in per_day] == [2, 1]


def test_doctypes_match_logic():
    visit = json.loads((DT / "customer_visit" / "customer_visit.json").read_text())
    fields = {f["fieldname"]: f for f in visit["fields"]}
    assert fields["status"]["options"].split("\n") == list(logic.VISIT_STATUSES)
    assert fields["customer_type"]["options"].split("\n") == list(logic.CUSTOMER_TYPES)
    project = json.loads((DT / "customer_visit_project" / "customer_visit_project.json").read_text())
    stage = next(f for f in project["fields"] if f["fieldname"] == "stage")
    assert stage["options"].split("\n") == list(logic.PROJECT_STAGES)
    for name in ("marketing_campaign", "customer_visit", "customer_visit_person", "customer_visit_project",
                 "marketing_bulletin", "marketing_bulletin_item", "marketing_bulletin_recipient",
                 "marketing_bulletin_customer", "marketing_settings"):
        doc = json.loads((DT / name / f"{name}.json").read_text())
        names = [f["fieldname"] for f in doc["fields"]]
        assert names == doc["field_order"], name
        assert len(names) == len(set(names)), name


def test_hooks_registered():
    hooks = (ROOT / "hooks.py").read_text()
    for path in ("marketing.on_communication", "marketing.on_opportunity_insert", "marketing.send_follow_ups",
                 "marketing.send_bulletins", "Customer Visit", "Marketing Campaign", "Marketing Bulletin"):
        assert path in hooks, path
