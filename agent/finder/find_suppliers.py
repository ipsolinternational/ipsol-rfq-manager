#!/usr/bin/env python3
"""Verified suppliers from the local database for the RFQ job.
  find_suppliers.py "<supplier group or keyword>" [country|China|Europe|USA|Japan] [limit]
Prints CSV: domain,name,country,groups,tier,kind,email,email_page,erp_supplier
"""
import csv, os, sqlite3, sys
EU = ("Germany", "Italy", "France", "Spain", "United Kingdom", "Netherlands", "Belgium", "Austria", "Switzerland", "Sweden",
      "Denmark", "Finland", "Norway", "Poland", "Czech Republic", "Portugal", "Ireland", "Greece", "Hungary", "Romania")
q = sys.argv[1]; region = sys.argv[2] if len(sys.argv) > 2 else ""; limit = int(sys.argv[3]) if len(sys.argv) > 3 else 200
con = sqlite3.connect(os.path.expanduser("~/ipsol-agent/data/suppliers.db")); con.row_factory = sqlite3.Row
sql = "SELECT * FROM company WHERE status='verified' AND email IS NOT NULL AND (groups LIKE ? OR name LIKE ? OR note LIKE ?)"
args = [f"%{q}%"] * 3
if region == "Europe":
    sql += " AND country IN (%s)" % ",".join("?" * len(EU)); args += list(EU)
elif region == "USA":
    sql += " AND country IN ('United States','USA')"
elif region:
    sql += " AND country = ?"; args.append(region)
sql += " ORDER BY CASE tier WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END, kind='Manufacturer' DESC LIMIT ?"; args.append(limit)
w = csv.writer(sys.stdout)
w.writerow(["domain", "name", "country", "groups", "tier", "kind", "email", "email_page", "erp_supplier"])
for r in con.execute(sql, args):
    w.writerow([r["domain"], r["name"], r["country"], r["groups"], r["tier"], r["kind"], r["email"], r["email_page"], r["erp_supplier"]])
