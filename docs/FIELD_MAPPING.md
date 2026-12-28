# Existing ERPNext Custom Field mapping

Baseline: 257 records across 50 DocTypes (owner CSV export, 2026-12-06). No duplicate fields should be created.

## Opportunity (10 existing)

- `custom_emails_today` — Int; REUSE
- `custom_rfq_progress` — Select; REUSE
- `custom_unread_emails` — Int; REUSE
- `custom_supplier_unread` — Int; REUSE
- `custom_customer_rfq_number` — Data; REUSE
- `custom_last_email_received` — Datetime; REUSE
- `custom_section_break_m77jk` — Section Break; REUSE
- `custom_customer_conversation` — Tab Break; REUSE
- `custom_customer_email_threads` — HTML; REUSE
- `custom_customer_quotation_deadline` — Datetime; REUSE

## Request for Quotation (7 existing)

- `custom_emails_today` — Int; REUSE
- `custom_unread_emails` — Int; REUSE
- `custom_internal_rfq_no` — Data; REUSE
- `custom_rfq_product_name` — Data; REUSE
- `custom_last_email_received` — Datetime; REUSE
- `custom_supplier_conversations` — Tab Break; REUSE
- `custom_supplier_email_threads` — HTML; REUSE

## Communication (5 existing)

- `company` — Link; REUSE
- `custom_rfq_read` — Check; REUSE
- `custom_rfq_supplier` — Link; REUSE
- `custom_customer_read` — Check; REUSE
- `custom_deal_opportunity` — Link; REUSE

## Supplier (1 existing)

- `supplier_name_in_arabic` — Data; REUSE

## Email Account (2 existing)

- `company` — Link; REUSE
- `create_lead_from_incoming_email` — Check; REUSE

## Request for Quotation Supplier (0 existing)

- No custom fields in the baseline.

## New fields added only if missing

The additive source of truth is `ipsol_comms/setup.py` (`FIELD_SPECS`). It creates new supplier group, business classification, verification, email-health, RFQ sender, comparison-sheet deadline/status, response status and reminder-hold fields. Existing fields are preserved without metadata modification.

The app does not create or modify Custom Fields on Sales Invoice, Sales Invoice Item, Company FBR, POS Invoice, Purchase Invoice or related tax integrations.
