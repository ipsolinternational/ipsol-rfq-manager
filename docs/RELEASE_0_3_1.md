# 0.3.1 — legacy read-status migration and conversation tab repair

## Problem

The reported Frappe Cloud update failed in the app's `after_migrate` hook while synchronizing Communication fields:

```text
ALTER TABLE tabCommunication MODIFY custom_customer_read tinyint(4) NOT NULL DEFAULT 0
MySQLdb.DataError: (1265, "Data truncated for column 'custom_customer_read' at row 1")
```

Existing values in that column were not compatible with the requested non-null numeric checkbox column. The traceback does not reveal the actual old value; NULL, blank strings or older textual representations can need normalization. The failed update was recovered to the previous build, so new app behavior was not confirmed installed.

Sites with the earlier customer conversation Client Script already have a tab named `custom_customer_conversation` and an HTML field named `custom_customer_email_threads`. The 0.3.0 installer added `ipsol_conversation_tab` and `ipsol_conversation`, while preserving the site's existing custom layout. The new controller mounted only in its own HTML field. After disabling the old Client Script, a bookmark pointing to the earlier tab could therefore open an empty area.

The screenshot reported for Opportunity `CRM-OPP-2026-00100` also showed **Fast Customer Email Preview**. That preview still finding messages is evidence that a retrieval path finds those emails. It does not verify the new interface, deployed revision, activation flag or browser asset cache.

## Repair

- Normalize the two known Communication read flags before Frappe schema synchronization, and before direct installer execution.
- Preserve valid zero/one values and record changed original flags in a private audit backup before updating them. Unknown legacy representations become unread after archival, rather than marking unseen messages read.
- Leave strict database validation enabled; do not drop fields or delete Communication records.
- Support the known legacy customer HTML field with the app conversation controller, retaining the existing tab and custom fields.
- Retain the canonical app fields for fresh installations and for conversation settings on upgraded layouts.
- Surface inactive-interface and missing-field conditions instead of silently leaving a blank area.
- Surface initial loading failures with a retry path.
- Show conversation activation and host metadata in the read-only Deployment Check.
- Report actual framework Server Script execution state and tolerate a missing mailbox company field while reporting migration problems.

The repair does not enable site flags automatically, delete old custom fields, restore old Server Scripts, fetch mail directly from IMAP, or change email matching permissions. Unsupported physical read-flag column types stop with a specific error rather than risking an implicit conversion.

Changed originals are stored as typed JSONL records under the site's `private/files/ipsol-conversation-read-flags/` directory, with private file permissions. This is outside Frappe Cloud's temporary database-backup directory. Files contain only Communication identifiers, read-flag values and their conversion reasons; they do not contain email bodies or attachments. No manual SQL or global SQL-mode relaxation is required.

## Apply

1. Take the normal site backup, deploy this release and complete the normal migrate/build/cache-clear/restart sequence. Confirm the site update finishes successfully rather than showing Recovered.
2. Set `ipsol_customer_conversation_app=1` and `ipsol_v13_customer_counters=1` when switching to the app interface.
3. Start a fresh ERPNext session. Confirm version **0.3.1** in Deployment Check.
4. Open the existing Customer Conversation tab on Opportunity and Quotation, including an older bookmark. Confirm Compose, Refresh and the message list are present.
5. Confirm correct company mailbox access, read tracking, Reply/Reply All and attachments using a controlled enquiry.

Keep old duplicate conversation and counter Client Scripts disabled once the app is active. Review unrelated scripts independently. `server_script_enabled=0` is compatible with this app, but any remaining custom Server Script cannot be relied on if framework execution is disabled.

## Optional read-only browser diagnostic

With a saved Opportunity open, the browser console can show only the app version, activation flag and presence of the relevant HTML fields:

```javascript
({
  app_version: frappe.boot.ipsol_rfq_manager_version,
  conversation_enabled: frappe.boot.ipsol_customer_conversation_app,
  app_html_present: !!cur_frm.fields_dict.ipsol_conversation,
  legacy_html_present: !!cur_frm.fields_dict.custom_customer_email_threads
})
```

Do not paste passwords, session cookies, encryption keys or other credentials into a diagnostic report.

## Verification scope

The regression suite exercises the real JavaScript controller with controlled form, metadata and UI boundaries. Python migration and diagnostics are tested against controlled Frappe boundaries. A separate CI job runs the repair against an isolated MariaDB database and attempts the same strict checkbox ALTER after normalization. These tests are distinct from a full Frappe site migration/browser test; the actual deployed site's configuration, permissions and email routing still need confirmation.
