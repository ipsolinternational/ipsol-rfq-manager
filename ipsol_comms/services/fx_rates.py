"""UAE Central Bank (CBUAE) exchange rates for NIKEON's AED books.

UAE VAT and corporate tax need foreign-currency amounts converted to AED at
the CBUAE rate, so every working day the rates published on centralbank.ae
are saved as ERPNext Currency Exchange records (currency -> AED, buying and
selling). ERPNext uses a saved record before asking the online service, so
quotations, orders, invoices and payments in USD / EUR / GBP / CHF / CNY /
JPY / AUD / INR get the CBUAE rate in NIKEON's books.

CBUAE publishes Monday to Friday at about 6 pm UAE time; on other days ERPNext
keeps using the latest saved rate.
"""
import re
from datetime import datetime

import frappe

URL = "https://www.centralbank.ae/umbraco/Surface/Exchange/GetExchangeRateAllCurrency?lang=en"
TO = "AED"
# CBUAE name -> ISO code (only currencies enabled in ERPNext are saved)
NAMES = {
    "US Dollar": "USD", "Euro": "EUR", "GB Pound": "GBP", "Swiss Franc": "CHF",
    "Chinese Yuan": "CNY", "Japanese Yen": "JPY", "Australian Dollar": "AUD",
    "Indian Rupee": "INR", "Saudi Riyal": "SAR",
}
# PKR is left out on purpose: IPSOL's PKR books follow State Bank of Pakistan rates.
ROW = re.compile(r"<td[^>]*>\s*([^<]+?)\s*</td>\s*<td[^>]*\bvalue\b[^>]*>\s*([0-9.]+)\s*</td>", re.I)
UPDATED = re.compile(r"Last updated:\s*(?:<[^>]+>\s*)*\w+day\s+(\d{1,2}\s+\w+\s+\d{4})", re.I)


def parse_rates(html):
    """Return (date or None, {ISO: rate}) from the CBUAE rates table."""
    rates = {}
    for name, value in ROW.findall(html or ""):
        code = NAMES.get(name.strip())
        if code and code not in rates:
            try:
                rate = float(value)
            except ValueError:
                continue
            if rate > 0:
                rates[code] = rate
    day = None
    m = UPDATED.search(html or "")
    if m:
        try:
            day = datetime.strptime(m.group(1), "%d %B %Y").date()
        except ValueError:
            day = None
    return day, rates


def _save(day, code, rate):
    """Create or update the code -> AED record for that day (buying and selling)."""
    name = frappe.db.get_value("Currency Exchange", {
        "date": day, "from_currency": code, "to_currency": TO,
        "for_buying": 1, "for_selling": 1})
    if name:
        if abs(float(frappe.db.get_value("Currency Exchange", name, "exchange_rate") or 0) - rate) > 1e-9:
            frappe.db.set_value("Currency Exchange", name, "exchange_rate", rate)
            return "updated"
        return "same"
    frappe.get_doc({
        "doctype": "Currency Exchange", "date": day, "from_currency": code,
        "to_currency": TO, "exchange_rate": rate, "for_buying": 1, "for_selling": 1,
    }).insert(ignore_permissions=True)
    return "created"


def fetch_cbuae():
    import requests
    resp = requests.get(URL, timeout=60, headers={"User-Agent": "Mozilla/5.0 (ERPNext CBUAE rates)"})
    resp.raise_for_status()
    return parse_rates(resp.text)


def daily_cbuae_rates():
    """Scheduler: save today's CBUAE rates. Never raises."""
    try:
        return _refresh()
    except Exception:
        frappe.log_error(frappe.get_traceback(), "CBUAE exchange rates")


@frappe.whitelist()
def refresh_cbuae_rates():
    """Run now from the browser (System Manager / Accounts Manager)."""
    frappe.only_for(("System Manager", "Accounts Manager"))
    return _refresh()


def _refresh():
    day, rates = fetch_cbuae()
    if not day or not rates:
        frappe.throw("Could not read the CBUAE exchange rates page.")
    enabled = set(frappe.get_all("Currency", filters={"enabled": 1}, pluck="name"))
    result = {}
    for code, rate in rates.items():
        if code in enabled and code != TO:
            result[code] = {"rate": rate, "status": _save(day, code, rate)}
    frappe.db.commit()
    return {"date": str(day), "source": "CBUAE", "rates": result}
