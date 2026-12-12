"""Exercise the app's actual unread and paging queries on an isolated SQL database."""
import importlib.util
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

from pypika import Query, Table, functions


def test_personal_counts_filter_sort_and_paging(monkeypatch):
    db = sqlite3.connect(":memory:")
    db.executescript("""
        create table docs(name text, modified int, visible int);
        insert into docs values ('A',2,1), ('B',1,1), ('C',3,1), ('private',4,0);
        create table Communication(name text, sent_or_received text, communication_medium text,
            message_id text);
        insert into Communication values ('a','Received','Email','mid-a'), ('b','Received','Email','mid-b'),
            ('internal','Received','Email',null), ('sent','Sent','Email',null),
            ('b-copy','Received','Email','mid-b');
        create table "IPSOL Conversation Link"(scope_name text, scope_doctype text,
            communication text, state text, is_internal int);
        insert into "IPSOL Conversation Link" values
            ('A','Opportunity','a','Included',0), ('A','Opportunity','a','Included',0),
            ('B','Opportunity','b','Included',0), ('B','Opportunity','b-copy','Included',0),
            ('C','Opportunity','internal','Included',1),
            ('C','Opportunity','sent','Included',0), ('C','Opportunity','a','Excluded',0),
            ('private','Opportunity','a','Included',0);
        create table "IPSOL Email Seen"(name text, user text, scope_name text,
            scope_doctype text, communication text);
        insert into "IPSOL Email Seen" values ('read-a','ahmad','A','Opportunity','a'),
            ('read-other','rafia','B','Request for Quotation','b');
    """)
    docs = Table("docs")
    def permitted(doctype, fields, **kwargs):
        return Query.from_(docs).select(*(docs[f] for f in fields)).where(docs.visible == 1)
    session = SimpleNamespace(user="ahmad")
    fake = SimpleNamespace(whitelist=lambda: lambda f: f, session=session, _dict=lambda **kw: SimpleNamespace(**kw),
                           qb=SimpleNamespace(DocType=Table, from_=Query.from_))
    monkeypatch.setitem(sys.modules, "frappe", fake)
    monkeypatch.setitem(sys.modules, "frappe.desk", SimpleNamespace(reportview=SimpleNamespace(execute=permitted)))
    monkeypatch.setitem(sys.modules, "frappe.utils", SimpleNamespace(cint=lambda v:int(v or 0)))
    monkeypatch.setitem(sys.modules, "frappe.query_builder.functions", functions)
    path = Path(__file__).parents[1] / "services" / "personal_list.py"
    spec = importlib.util.spec_from_file_location("personal_list_query_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    args = SimpleNamespace(doctype="Opportunity", filters=[], order_by="`tabOpportunity`.`modified` desc",
                           start=0, page_length=1, limit=0)
    def page():
        return db.execute(str(module.page_query(args))).fetchall()
    # 'b' and 'b-copy' are one email stored by two mailboxes: counted once.
    assert page() == [("B", 1)]
    args.start = 1
    assert page() == [("C", 0)]
    args.filters = [["Opportunity", "custom_unread_emails", ">", 0]]
    args.order_by = "`tabOpportunity`.`modified` desc, `tabOpportunity`.`name` desc"
    args.start, args.page_length = 0, 20
    assert page() == [("B", 1)]
    # Read state is shared: 'a' opened by ahmad is read for rafia too.
    session.user = "rafia"
    assert page() == [("B", 1)]
    assert len(db.execute(str(module.page_query(args, count_only=True))).fetchall()) == 1
    # The "Unread emails (N)" button: Opportunities with unread email, and unread emails.
    assert db.execute(str(module.unread_total_query("Opportunity"))).fetchall() == [(1, 1)]
    db.execute("alter table docs add column status text")
    db.execute("update docs set status=case when name='A' then 'Open' else 'Closed' end")
    args.filters = []
    args.order_by = "`tabOpportunity`.`status_field` asc, `tabOpportunity`.`name` asc"
    assert page() == [("B", 1), ("A", 0), ("C", 0)]
    db.close()
