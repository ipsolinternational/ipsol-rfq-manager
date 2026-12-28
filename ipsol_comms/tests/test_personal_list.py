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
            message_id text, sender text);
        insert into Communication values ('a','Received','Email','mid-a','buyer@client.com'),
            ('b','Received','Email','mid-b','buyer@client.com'),
            ('internal','Received','Email',null,'buyer@client.com'), ('sent','Sent','Email',null,'sales@ipsol-intl.com'),
            ('b-copy','Received','Email','mid-b','Buyer <buyer@client.com>'),
            ('our-forward','Received','Email','mid-f','Sales <sales@ipsol-intl.com>'),
            ('a-copy','Received','Email','mid-a','buyer@client.com');
        create table "IPSOL Conversation Link"(scope_name text, scope_doctype text,
            communication text, state text, is_internal int);
        insert into "IPSOL Conversation Link" values
            ('A','Opportunity','a','Included',0), ('A','Opportunity','a','Included',0),
            ('B','Opportunity','b','Included',0), ('B','Opportunity','b-copy','Included',0),
            ('C','Opportunity','internal','Included',1),
            ('C','Opportunity','sent','Included',0), ('C','Opportunity','a','Excluded',0),
            ('private','Opportunity','a','Included',0),
            ('A','Opportunity','our-forward','Included',0), ('A','Opportunity','a-copy','Included',0);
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
    def counts():
        return dict(db.execute(str(module.counts_query("Opportunity"))).fetchall())
    # 'b' and 'b-copy' are one email stored by two mailboxes: counted once.
    # On A: 'a' was opened, so its unopened copy 'a-copy' (same Message-ID) is
    # read too, and our own forward from sales@ is never unread.
    assert counts() == {"B": 1, "private": 1}  # private: hidden by permissions in the list
    # The list follows the chosen sort (modified desc): C, A, B.
    args.page_length = 3
    assert page() == [("C", 0), ("A", 0), ("B", 1)]
    args.start, args.page_length = 1, 1
    assert page() == [("A", 0)]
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
    # Opening the other copy of B's email clears it as well.
    db.execute("insert into \"IPSOL Email Seen\" values ('read-b','rafia','B','Opportunity','b-copy')")
    assert counts() == {"private": 1}
    # A new email from the customer raises the count again.
    db.execute("insert into Communication values ('c-new','Received','Email','mid-new','buyer@client.com')")
    db.execute("insert into \"IPSOL Conversation Link\" values ('C','Opportunity','c-new','Included',0)")
    assert counts() == {"C": 1, "private": 1}
    db.close()
