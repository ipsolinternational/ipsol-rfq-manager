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
