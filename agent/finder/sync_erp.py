#!/usr/bin/env python3
"""Hourly: add verified finder suppliers to ERPNext with the right groups (no AI).

Reads ~/ipsol-agent/data/suppliers.db (filled by supplier_finder.py), and for each
verified company with its own published email that is not yet linked to ERPNext:
  * never India / Israel / Iran (country, .in/.il/.ir email or website)
  * duplicate check in ERPNext by name, email domain and website domain:
      - exists  -> link it, and fill EMPTY secondary group slots only (primary kept)
      - new     -> Supplier (primary group + up to 5 secondary groups, country,
                   website, RFQ email, Verified, source page) + primary Contact
  * a company with no recognisable supplier group is skipped, never guessed

  sync_erp.py run 100     # add up to 100 (cron, hourly)
  sync_erp.py dry 20      # show what would be added, change nothing
  sync_erp.py stats
Needs ERP_KEY / ERP_SECRET (from ~/ipsol-agent/.erp.env). Never prints them.
"""
import datetime, json, os, re, sqlite3, sys, time, urllib.error, urllib.parse, urllib.request

URL = os.environ.get("ERP_URL", "https://erp.ipsol-intl.com").rstrip("/")
DB = os.path.expanduser("~/ipsol-agent/data/suppliers.db")
BANNED = ("india", "israel", "iran")
BANNED_TLD = (".in", ".il", ".ir", ".co.in", ".co.il", ".co.ir")
COUNTRY_FIX = {"usa": "United States", "us": "United States", "united states of america": "United States",
               "uk": "United Kingdom", "great britain": "United Kingdom", "england": "United Kingdom",
               "uae": "United Arab Emirates", "south korea": "Korea, Republic of", "korea": "Korea, Republic of",
               "russia": "Russian Federation", "czechia": "Czech Republic", "vietnam": "Vietnam", "viet nam": "Vietnam"}
# Product words seen on the supplier's own site -> ERPNext supplier group (secondary groups / fallback)
KEYWORDS = [
    ("steam trap", "Steam Traps & Spares Suppliers"), ("rupture disc", "Rupture Discs Suppliers"),
    ("heat exchanger", "Heat Exchanger Spares Suppliers"), ("thermocouple", "Primary Instruments & Elements Suppliers"),
    ("flowmeter", "Primary Instruments & Elements Suppliers"), ("flow meter", "Primary Instruments & Elements Suppliers"),
    ("transmitter", "Plant Instruments & Spares Suppliers"), ("gauge", "Plant Instruments & Spares Suppliers"),
    ("valve", "Process Valves & Spares Suppliers"), ("actuator", "Control Valves & Spares Suppliers"),
    ("flange", "Flanges Suppliers"), ("fitting", "Pipe Fittings Suppliers"), ("pipe", "Pipes Suppliers"),
    ("tube", "Tubes Suppliers"), ("gasket", "Gaskets & Sheets Suppliers"), ("packing", "Packings Suppliers"),
    ("seal", "Mechanical Seals Suppliers"), ("bolt", "Stud Bolts & Nuts Suppliers"),
    ("fastener", "Nails, Screws, Washers & Fasteners Suppliers"), ("pump", "Pump Spares Suppliers"),
    ("compressor", "Compressors, Blowers & Fans Spares Suppliers"), ("strainer", "Strainers & Spares Suppliers"),
    ("conveyor", "Conveyor Belts & Loaders Suppliers"), ("boiler", "Boiler Spares Suppliers"),
    ("refractory", "Refractory & Insulating Materials Suppliers"), ("castable", "Refractory & Insulating Materials Suppliers"),
    ("insulation", "Refractory & Insulating Materials Suppliers"), ("forging", "Ferrous & Non-Ferrous Products Suppliers"),
    ("hose", "Flexible Hoses & Hose Connections Suppliers"), ("filter", "Filters & Spares Suppliers"),
    ("bearing", "Bearings & Accessories Suppliers"), ("motor", "Electrical Motors & Spares Suppliers"),
    ("cable", "Electrical Cables & Wires Suppliers"), ("welding", "Welding Products Suppliers"),
]


def api(method, path, data=None, params=None):
    """ERPNext API call. Local first (no Cloudflare), with retries on 429/5xx."""
    key, sec = os.environ.get("ERP_KEY"), os.environ.get("ERP_SECRET")
    if not key or not sec:
        sys.exit("ERP_KEY/ERP_SECRET missing - run from ~/ipsol-agent with .erp.env loaded")
    base = os.environ.get("ERP_SYNC_URL") or URL
    host = os.environ.get("ERP_SYNC_HOST")
    url = base.rstrip("/") + path + ("?" + urllib.parse.urlencode(params) if params else "")
    body = json.dumps(data).encode() if data is not None else None
    headers = {"Authorization": f"token {key}:{sec}", "Content-Type": "application/json",
               "Accept": "application/json", "User-Agent": "ipsol-agent-sync"}
    if host:
        headers["Host"] = host
    last = None
    for attempt in range(4):
        time.sleep(0.15)  # gentle: never hammer ERPNext
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                last = f"HTTP {e.code}"
                time.sleep((5, 15, 40)[attempt])
                continue
            m = re.search(r'"message\\?":\s*\\?"([^"\\]{0,200})', msg)
            raise RuntimeError(f"HTTP {e.code}: {m.group(1) if m else msg[:200]}")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = str(e)
            if attempt < 3:
                time.sleep((5, 15, 40)[attempt])
                continue
            raise RuntimeError(f"connection: {last[:150]}")
    raise RuntimeError(last or "failed")


def get_list(doctype, filters, fields=("name",), limit=20):
    return api("GET", f"/api/resource/{urllib.parse.quote(doctype)}", params={
        "filters": json.dumps(filters), "fields": json.dumps(list(fields)), "limit_page_length": limit}).get("data", [])


def db():
    con = sqlite3.connect(DB, timeout=60); con.row_factory = sqlite3.Row
    cols = {r[1] for r in con.execute("PRAGMA table_info(company)")}
    for c in ("erp_status", "erp_synced"):
        if c not in cols:
            con.execute(f"ALTER TABLE company ADD COLUMN {c} TEXT")
    con.commit()
    return con


def host(u):
    u = (u or "").strip().lower()
    if not u:
        return ""
    if "://" not in u:
        u = "http://" + u
    h = urllib.parse.urlparse(u).hostname or ""
    return h[4:] if h.startswith("www.") else h


def banned(row):
    c = (row["country"] or "").strip().lower()
    if any(c.startswith(b) for b in BANNED):
        return True
    for d in (host(row["website"]), (row["email"] or "").split("@")[-1].lower(), (row["domain"] or "").lower()):
        if d and any(d.endswith(t) for t in BANNED_TLD):
            return True
    return False


def groups_for(row, known):
    """Primary + secondary groups. The groups named for the company come first, in order.
    Website product words are only a fallback: used only when the company has fewer than
    2 named groups, at most 2 extra, and only specific product words (not generic ones
    like seal / motor / filter / bolt / cable that appear on many unrelated sites)."""
    text = row["groups"] or ""
    found = sorted({(text.find(g), g) for g in known if g in text})
    out = [g for _, g in found]
    if len(out) >= 2:
        return out[0], out[1:6]
    weak = {"seal", "motor", "filter", "bolt", "fastener", "cable", "pipe", "tube", "hose", "gauge", "packing",
            "insulation", "welding", "actuator", "fitting", "bearing"}
    low = (row["note"] or "").lower()
    products = low.split("products:", 1)[1].split("|", 1)[0] if "products:" in low else ""
    extra = []
    for word, g in KEYWORDS:
        if g in known and g not in out and g not in extra and re.search(r"\b" + re.escape(word), products):
            if out and word in weak:
                continue
            extra.append(g)
    out += extra[:2] if out else extra[:3]
    if not out:
        return None, []
    return out[0], out[1:6]


def existing(row):
    name = (row["name"] or "").strip()
    dom = host(row["website"]) or (row["domain"] or "").lower()
    edom = (row["email"] or "").split("@")[-1].lower()
    ors = []
    if name:
        ors.append(["supplier_name", "=", name])
    for d in {dom, edom} - {""}:
        ors += [["custom_ipsol_rfq_email", "like", f"%@{d}"], ["email_id", "like", f"%@{d}"],
                ["website", "like", f"%{d}%"]]
    if not ors:
        return None
    fields = ["name", "supplier_group"] + [f"custom_ipsol_secondary_group_{i}" for i in range(1, 6)]
    rows = api("GET", "/api/resource/Supplier", params={"or_filters": json.dumps(ors),
               "fields": json.dumps(fields), "limit_page_length": 1}).get("data", [])
    return rows[0] if rows else None


def country_of(row, countries):
    c = (row["country"] or "").strip()
    c = COUNTRY_FIX.get(c.lower(), c)
    if c in countries:
        return c
    if c.lower() in ("turkey", "türkiye") :
        return next((x for x in ("Turkey", "Türkiye") if x in countries), None)
    return None


def sync(limit, dry):
    con = db()
    known = {g["name"] for g in get_list("Supplier Group", [["is_group", "=", 0]], ("name",), 500)}
    countries = {c["name"] for c in get_list("Country", [], ("name",), 400)}
    classes = {"manufacturer": "Manufacturer", "trader": "Trader", "stockist": "Stockist",
               "manufacturer & trader": "Manufacturer & Trader"}
    rows = con.execute("""SELECT * FROM company WHERE status='verified' AND email IS NOT NULL AND email<>''
                          AND (erp_supplier IS NULL OR erp_supplier='') AND (erp_status IS NULL OR erp_status='error')
                          ORDER BY (priority IS NULL), CASE tier WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END
                          LIMIT ?""", (limit,)).fetchall()
    tally = {"added": 0, "linked": 0, "groups_added": 0, "banned": 0, "no_group": 0, "error": 0}
    now = datetime.datetime.now().isoformat(timespec="seconds")
    for r in rows:
        def mark(st, sup=None):
            if dry:
                return
            con.execute("UPDATE company SET erp_status=?, erp_supplier=COALESCE(?,erp_supplier), erp_synced=? WHERE domain=?",
                        (st, sup, now, r["domain"]))
            con.commit()  # save at once: never hold the finder database locked
        try:
            if banned(r):
                tally["banned"] += 1; mark("banned"); continue
            primary, secondary = groups_for(r, known)
            if not primary:
                tally["no_group"] += 1; mark("no_group"); continue
            ex = existing(r)
            if ex:
                have = {ex.get("supplier_group")} | {ex.get(f"custom_ipsol_secondary_group_{i}") for i in range(1, 6)}
                add = [g for g in [primary] + secondary if g not in have]
                upd = {}
                for i in range(1, 6):
                    if add and not ex.get(f"custom_ipsol_secondary_group_{i}"):
                        upd[f"custom_ipsol_secondary_group_{i}"] = add.pop(0)
                if upd and not dry:
                    api("PUT", f"/api/resource/Supplier/{urllib.parse.quote(ex['name'])}", upd)
                tally["linked"] += 1; tally["groups_added"] += len(upd)
                print(("DRY " if dry else "") + f"LINK  {ex['name']} +{len(upd)} group(s)")
                mark("linked", ex["name"]); continue
            doc = {"supplier_name": r["name"].strip()[:140], "supplier_type": "Company", "supplier_group": primary,
                   "custom_ipsol_verification": "Verified", "custom_ipsol_rfq_email": r["email"].lower(),
                   "custom_ipsol_capability_notes": f"Source: finder, own website {r['email_page'] or r['website'] or ''} | "
                                                    f"{(r['note'] or '').strip()[:300]}"}
            for i, g in enumerate(secondary, 1):
                doc[f"custom_ipsol_secondary_group_{i}"] = g
            c = country_of(r, countries)
            if c:
                doc["country"] = c
            if r["website"]:
                doc["website"] = r["website"] if r["website"].startswith("http") else "http://" + r["website"]
            k = classes.get((r["kind"] or "").strip().lower())
            if k:
                doc["custom_ipsol_business_classification"] = k
            if dry:
                print(f"DRY   ADD {doc['supplier_name']} | {c or '-'} | {primary} | +{len(secondary)} secondary | {r['email']}")
                tally["added"] += 1; continue
            sup = api("POST", "/api/resource/Supplier", doc)["data"]["name"]
            contact = api("POST", "/api/resource/Contact", {
                "first_name": doc["supplier_name"][:100], "company_name": doc["supplier_name"][:140],
                "email_ids": [{"email_id": r["email"].lower(), "is_primary": 1}],
                "links": [{"link_doctype": "Supplier", "link_name": sup}]})["data"]["name"]
            api("PUT", f"/api/resource/Supplier/{urllib.parse.quote(sup)}", {"supplier_primary_contact": contact})
            print(f"ADD   {sup} | {c or '-'} | {primary} | +{len(secondary)} secondary | {r['email']}")
            tally["added"] += 1; mark("added", sup)
        except Exception as e:
            tally["error"] += 1
            print(f"ERROR {r['name']}: {str(e)[:160]}")
            if not dry:
                con.execute("UPDATE company SET erp_status='error', erp_synced=?, note=TRIM(COALESCE(note,'')||' | erp: '||?) "
                            "WHERE domain=?", (now, str(e)[:120], r["domain"]))
        if not dry:
            con.commit()
    if not dry:
        con.commit()
    con.close()
    print(datetime.datetime.now().strftime("%F %T"), ("DRY " if dry else "") + "sync", json.dumps(tally), flush=True)


def stats():
    con = db()
    for r in con.execute("""SELECT status, COALESCE(erp_status, CASE WHEN erp_supplier<>'' THEN 'in ERPNext' ELSE 'not yet' END) s,
                            COUNT(*) n FROM company WHERE status='verified' GROUP BY s ORDER BY n DESC"""):
        print(f"verified  {r['s']:12} {r['n']}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "stats"
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 100
    if cmd == "stats":
        stats()
    else:
        sync(n, dry=(cmd == "dry"))
