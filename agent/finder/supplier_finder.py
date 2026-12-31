#!/usr/bin/env python3
"""IPSOL / NIKEON supplier email finder - runs free on the server, no AI.

Visits each supplier website, finds the company's own published sales email,
checks that the company really supplies industrial products, and saves the
result in ~/ipsol-agent/data/suppliers.db. The RFQ job reads verified
suppliers from there (tools/find_suppliers.py).

Order: PRIORITY rows (for a live case) -> tier High -> Medium -> Medium-unverified.
Never: India-flagged, Israel, marketplaces, free-mail addresses, guessed emails.

  supplier_finder.py import   # first time: build the database from the CSV files
  supplier_finder.py run 300  # check the next 300 companies (cron does this)
  supplier_finder.py stats    # counts by status
"""
import csv, gzip, html, json, os, re, sqlite3, socket, ssl, sys, time, datetime
import urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor

BASE = os.path.expanduser("~/ipsol-agent/data")
DB = os.path.join(BASE, "suppliers.db")
socket.setdefaulttimeout(12)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE

FREE = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com", "163.com", "126.com", "qq.com", "sina.com",
        "foxmail.com", "aliyun.com", "yeah.net", "msn.com", "icloud.com", "aol.com", "mail.ru", "yandex.ru", "gmx.de",
        "web.de", "rediffmail.com", "sohu.com", "139.com", "yahoo.co.in", "yahoo.co.uk", "protonmail.com"}
BAD_LOCAL = ("hr", "job", "jobs", "career", "careers", "recruit", "privacy", "abuse", "webmaster", "noreply", "no-reply",
             "donotreply", "invoice", "accounts", "account", "billing", "complaint", "gdpr", "dpo", "postmaster", "press",
             "media", "example", "test", "user", "name", "email", "your", "wix", "sentry")
PREFER = ("export", "overseas", "international", "intl", "sales", "inquiry", "enquiry", "marketing", "info", "contact")
PRODUCT_WORDS = ("valve", "pipe", "tube", "fitting", "flange", "gasket", "seal", "bolt", "fastener", "pump", "compressor",
                 "instrument", "gauge", "transmitter", "steam trap", "strainer", "rupture disc", "conveyor", "belt", "boiler",
                 "refractory", "insulation", "castable", "steel", "forging", "hose", "actuator", "filter", "bearing", "motor",
                 "cable", "welding", "heat exchanger", "thermocouple", "flowmeter", "flow meter", "packing", "nozzle",
                 "spare parts", "manufacturer", "factory", "industrial")
PARKED = ("domain is for sale", "buy this domain", "domain for sale", "parked free", "this domain may be for sale",
          "sedo", "hugedomains", "dan.com", "domain has expired", "account suspended", "under construction")
SKIP_DOMAINS = ("alibaba.", "made-in-china.", "indiamart.", "tradeindia.", "facebook.", "linkedin.", "amazon.", "ebay.",
                "globalsources.", "ec21.", "tradekey.", "europages.", "kompass.")
CONTACT_RE = re.compile(r'href=["\']([^"\'#]*(?:contact|about|lianxi|kontakt|contatti|contacto|contato|impressum)[^"\']*)["\']', re.I)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,12}")


def db():
    con = sqlite3.connect(DB, timeout=60)
    con.row_factory = sqlite3.Row
    return con


def schema(con):
    con.executescript("""
    CREATE TABLE IF NOT EXISTS company (
      domain TEXT PRIMARY KEY, name TEXT, country TEXT, website TEXT, groups TEXT, tier TEXT, kind TEXT,
      priority TEXT, status TEXT DEFAULT 'pending', email TEXT, email_page TEXT, note TEXT, erp_supplier TEXT,
      checked TEXT, tries INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS company_status ON company(status, tier);
    CREATE INDEX IF NOT EXISTS company_groups ON company(groups);""")


def do_import():
    os.makedirs(BASE, exist_ok=True)
    con = db(); schema(con)
    n = 0
    idx = os.path.join(BASE, "supplier_index.csv.gz")
    if os.path.exists(idx):
        with gzip.open(idx, "rt", encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                if (r.get("flag") or "").startswith("India") or (r.get("country") or "").lower() == "israel" \
                        or (r.get("tier") or "") == "Low":
                    continue
                status = "verified" if r.get("email") else "pending"
                con.execute("""INSERT OR IGNORE INTO company(domain,name,country,website,groups,tier,kind,status,email,note)
                               VALUES(?,?,?,?,?,?,?,?,?,?)""",
                            (r["domain"].lower(), r.get("name"), r.get("country"), r.get("website"), r.get("groups"),
                             r.get("tier"), r.get("kind"), status, r.get("email") or None, r.get("status_note")))
                n += 1
    q = os.path.join(BASE, "email_queue.csv")
    if os.path.exists(q):
        with open(q, encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                st = r.get("status") or "pending"
                st = "verified" if st in ("verified", "added") else st
                note = r.get("note") or ""
                pr = re.search(r"PRIORITY (CRM-OPP-\d{4}-\d+)", note)
                con.execute("""INSERT INTO company(domain,name,country,website,groups,tier,kind,priority,status,email,email_page,note,erp_supplier)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                               ON CONFLICT(domain) DO UPDATE SET status=excluded.status, email=COALESCE(excluded.email,company.email),
                               email_page=excluded.email_page, groups=COALESCE(excluded.groups,company.groups),
                               priority=excluded.priority, note=excluded.note, erp_supplier=excluded.erp_supplier""",
                            (r["domain"].lower(), r.get("name"), r.get("country"), r.get("website"), r.get("erp_groups"),
                             r.get("tier"), r.get("kind"), pr.group(1) if pr else None, st, r.get("email") or None,
                             r.get("email_page") or None, note, r.get("erp_supplier") or None))
                n += 1
    con.commit()
    print(f"imported {n} rows")
    stats()


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=12, context=CTX) as r:
        final = r.geturl()
        raw = r.read(1_500_000)
        cs = r.headers.get_content_charset() or "utf-8"
    return final, raw.decode(cs, errors="replace")


def clean_text(page):
    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", page)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


def emails_in(page):
    p = html.unescape(page)
    p = re.sub(r"\s*(\[at\]|\(at\)|\{at\}| at )\s*", "@", p, flags=re.I)
    p = re.sub(r"\s*(\[dot\]|\(dot\))\s*", ".", p, flags=re.I)
    out = []
    for e in EMAIL_RE.findall(p):
        e = e.strip(".").lower()
        if re.search(r"\.(png|jpe?g|gif|svg|webp|css|js)$", e) or "@2x" in e:
            continue
        out.append(e)
    return list(dict.fromkeys(out))


def root(d):
    d = d.lower().split(":")[0]
    parts = d.split(".")
    if len(parts) > 2 and parts[-2] in ("com", "co", "net", "org", "gov", "ac", "edu") and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def choose(emails, domain):
    own = []
    for e in emails:
        local, dom = e.split("@", 1)
        if dom in FREE or root(dom) != root(domain):
            continue
        if any(local == b or local.startswith(b + ".") or local.startswith(b + "_") for b in BAD_LOCAL):
            continue
        own.append(e)
    if not own:
        return None
    for pref in PREFER:
        for e in own:
            if e.split("@")[0].startswith(pref):
                return e
    return own[0]


def check(row):
    domain = row["domain"]
    if any(s in domain for s in SKIP_DOMAINS):
        return {"status": "not_relevant", "note": "marketplace"}
    url = row["website"] or f"http://www.{domain}"
    if not url.startswith("http"):
        url = "http://" + url
    try:
        final, page = fetch(url)
    except Exception as e:
        return {"status": "site_down", "note": str(e)[:80]}
    host = urllib.parse.urlparse(final).hostname or ""
    text = clean_text(page)[:20000]
    low = text.lower()
    if any(p in low for p in PARKED) or len(low) < 200:
        return {"status": "parked", "note": "parked/empty"}
    if any(s in host for s in SKIP_DOMAINS):
        return {"status": "not_relevant", "note": "redirects to marketplace"}
    if re.search(r"\+91[\s\-]?\d{4}|\bindia\b.{0,40}\b(pvt|private) ltd", low) and (row["country"] or "").lower() != "pakistan":
        return {"status": "india", "note": "Indian address"}
    hits = [w for w in PRODUCT_WORDS if w in low]
    if len(hits) < 2:
        return {"status": "not_relevant", "note": "no industrial products found"}
    found = emails_in(page)
    email, page_url = choose(found, host or domain), final
    if not email:
        links = []
        for h in CONTACT_RE.findall(page)[:6]:
            u = urllib.parse.urljoin(final, h)
            if root(urllib.parse.urlparse(u).hostname or "") == root(host or domain) and u not in links:
                links.append(u)
        for u in links[:3]:
            try:
                _, p2 = fetch(u)
            except Exception:
                continue
            email = choose(emails_in(p2), host or domain)
            if email:
                page_url = u
                break
    if not email:
        return {"status": "no_email", "note": "products: " + ", ".join(hits[:5])}
    genuine = bool(re.search(r"(tel|phone|fax|\+\d{2})", low)) or "address" in low
    if row["tier"] == "Medium-unverified" and not genuine:
        return {"status": "not_relevant", "note": "no address/phone on site"}
    return {"status": "verified", "email": email, "email_page": page_url,
            "note": "products: " + ", ".join(hits[:6]) + f" | checked {datetime.date.today()}"}


def run(limit):
    con = db(); schema(con)
    rows = con.execute("""SELECT * FROM company WHERE status='pending' AND tries < 2
                          ORDER BY (priority IS NULL), CASE tier WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END
                          LIMIT ?""", (limit,)).fetchall()
    if not rows:
        print("nothing pending"); return
    con.executemany("UPDATE company SET tries=tries+1 WHERE domain=?", [(r["domain"],) for r in rows]); con.commit()
    start = time.time()
    with ThreadPoolExecutor(max_workers=12) as ex:
        results = list(ex.map(lambda r: (r["domain"], check(r)), rows))
    for dom, res in results:
        con.execute("""UPDATE company SET status=?, email=COALESCE(?,email), email_page=COALESCE(?,email_page),
                       note=TRIM(COALESCE(note,'') || ' ' || ?), checked=? WHERE domain=?""",
                    (res["status"], res.get("email"), res.get("email_page"), res.get("note", ""),
                     datetime.datetime.now().isoformat(timespec="seconds"), dom))
    con.commit()
    counts = {}
    for _, res in results:
        counts[res["status"]] = counts.get(res["status"], 0) + 1
    print(datetime.datetime.now().strftime("%F %T"), f"checked {len(rows)} in {time.time()-start:.0f}s", json.dumps(counts))


def stats():
    con = db(); schema(con)
    for r in con.execute("SELECT tier, status, COUNT(*) n FROM company GROUP BY tier, status ORDER BY tier, n DESC"):
        print(f"{r['tier'] or '-':18} {r['status']:13} {r['n']}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "stats"
    {"import": do_import, "stats": stats}.get(cmd, lambda: run(int(sys.argv[2]) if len(sys.argv) > 2 else 300))()
