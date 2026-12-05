# Rollback cleanup: exact a6c0f84-era ERPNext layout

Target historical source: a6c0f847bc8f72add3e3c8401c47392f6a3cae55.
The latest main has already restored that code tree. The only additional files
on main are the deliberately one-time cleanup module and its migration hook.

## Why the extra fields survived

Git rollback removes source code but cannot remove Custom Field, Property Setter,
custom DocType, Role and Workspace records already stored in the site database.
The new Opportunity follow-up/target fields and the additional Customer
Conversation tab are examples.

## Review without deleting anything

After deploying the cleanup module on a site where its flags remain 0, a System
Manager can call:

/api/method/ipsol_rfq_manager.rollback_cleanup.preview

The response lists the exact Custom Fields and app-owned custom DocTypes that
would be deleted, including existing record counts. The preview never deletes.

## Destructive cleanup (only after verified backup)

1. Confirm a completed Frappe Cloud database AND private/public files backup.
2. Review the preview list and record counts. Records in app-specific 0.3.x
   DocTypes will be deleted along with the DocType. This cannot be undone without
   restoring the backup.
3. Add these two *site-specific* Frappe Cloud Site Config keys as numeric 1:

   ipsol_cleanup_after_a6c0f84 = 1
   ipsol_cleanup_backup_confirmed = 1

4. Migrate/update the site with main including the cleanup hook. Migration calls
   original ensure_fields(), then rollback_cleanup.maybe_cleanup().
5. Confirm the job is Success, refresh Desk and verify:
   * Opportunity has one original Customer Conversation tab, not two.
   * Opportunity and Quotation do not show the extra Next Follow Up,
     Customer Target Total, Offer Stage or Sales Management custom section.
   * The new 0.3.x IPSOL Trading workspace and extra DocTypes are gone.
   * Original RFQ bulk selection, V10 supplier email conversation HTML and
     original Supplier classification remain.
   * Existing RFQs, Supplier Quotations, emails, FBR and core ERPNext data remain.
6. Set both one-time cleanup flags back to numeric 0.
7. After confirming success, remove the one-time cleanup file and hook by
   creating a final commit restoring the identical a6c0f84 Git tree.

## Preserved

* All standard ERPNext transaction/customer/supplier/order/invoice records.
* Email Communication and File records. Do not delete message history.
* Custom Field values and prior scripts from before a6c0f84, including
  custom_supplier_email_threads, custom_rfq_supplier, custom_rfq_read,
  custom_customer_read, custom_deal_opportunity, and the original RFQ numbers.
* RFQ dispatch controls, Supplier primary + secondary classifications and
  IPSOL Email Reservation.
* FBR E-Invoicing code/records and unrelated Custom Fields/Doctypes.

## Not performed automatically

The cleanup does not delete manually created Client Script and Server Script
records, or unrelated site-config entries. Those require separate review.
Do not wipe all custom fields or all Property Setters from the site. Those
often belong to the live business, FBR and native ERPNext workflows.

## Fail-safe behaviour

Both flags default to off. The hook is idempotent: after successful execution
it saves a one-time completion marker. If backup confirmation is missing it
raises a clear error rather than deleting anything. All deletions use explicit
allowlists, and custom DocTypes are removed only if owned by this app.

## Field audit of all later app customizations

Audited post-a6c0f84 source files: install.py, conversation_schema.py, conversation_layout.py,
procurement_schema.py, operations_schema.py and intelligence_schema.py at commit 46d0690.

| DocType | Later custom fields designated for cleanup |
| --- | --- |
| Opportunity | ipsol_sales_section; ipsol_next_follow_up; ipsol_sales_owner; ipsol_customer_target; ipsol_offer_stage; new conversation layout |
| Quotation | Same sales management fields; ipsol_revision_of; ipsol_revision_reason; ipsol_costing; conversation layout |
| Lead | ipsol_conversation_company; conversation layout; post-target customer RFQ field and counters |
| Request for Quotation | Conversation layout only |
| Supplier Quotation | ipsol_revises; ipsol_revision; ipsol_comparison_cost; ipsol_normalized_incoterm; ipsol_normalized_place; ipsol_price_entry_required; ipsol_prices_reviewed; ipsol_technical_compliance; custom_delivery_time; conversation layout; new counters |
| Request for Quotation Item | ipsol_opportunity_item |
| Supplier Quotation Item | ipsol_opportunity_item; ipsol_technical_compliance; ipsol_technical_deviation; ipsol_manufacturer; ipsol_origin; ipsol_alternative_for; ipsol_minimum_qty; ipsol_delivery_days; ipsol_volume_per_unit; ipsol_hs_code; ipsol_duty_pct |
| Quotation Item; Sales Order Item | ipsol_opportunity_item |
| Sales Order | ipsol_costing; ipsol_opportunity; ipsol_intercompany_deal; conversation layout; post-target counters and customer RFQ reference |
| Purchase Order | ipsol_costing; ipsol_opportunity; ipsol_intercompany_deal; conversation layout; post-target counters |
| Delivery Note; Sales Invoice | Conversation layout; post-target counters and customer RFQ reference |
| Purchase Receipt; Purchase Invoice | Conversation layout; post-target counters |
| Supplier | custom_supplier_rating (only if post-target) |
| Company | ipsol_minimum_margin |
| ToDo | ipsol_action_key |
| Communication; Email Account | ipsol_company (not the older email linking and read flags) |

Each of the 11 commercial DocTypes receives three later layout fields:
ipsol_conversation_tab, ipsol_conversation_section, ipsol_conversation.
Later counters on eight other DocTypes are custom_unread_emails, custom_emails_today,
custom_supplier_unread, custom_last_email_received; customer RFQ reference
fields are scheduled only on the customer-facing documents.

Generic custom_ fields are deleted only if their creation timestamps postdate
the exact a6c0f84 commit time (December 4, 2026, 04:42:18 UTC, converted
to the ERPNext system timezone). Older records remain and appear in
skipped_pre_target_shared_fields. Any unknown newer ipsol_ fields appear in
unclassified_ipsol_fields_manual_review_only and require explicit review.

After the first cleanup, the revised completion key
ipsol_cleanup_a6c0f84_all_doctypes_complete allows a second audit of still
present post-target fields. Both backup and cleanup flags remain required.

Fourteen post-target custom DocTypes are separately listed by the preview;
the original IPSOL Email Reservation and baseline Supplier/RFQ fields remain.

The audit also reports other_recent_custom_fields_manual_review_only: every
Custom Field created after a6c0f84 that is not on the known IPSOL allowlist,
regardless of its DocType or fieldname. These are never automatically removed,
because they may belong to FBR, another app or an independently developed
business process. Review the live inventory before authorizing further cleanup.
