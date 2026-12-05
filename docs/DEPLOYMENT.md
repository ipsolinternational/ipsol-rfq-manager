# Deploy and activate 0.3.4

Version **0.3.4** adds original email formatting and pictures within the approved
conversation design on all 11 supported documents. Rebuild assets and reload the
browser so the new shared email renderer is loaded. Run migration after deploying
the new source: the layout repair introduced in 0.3.3 moves
the app panel into a dedicated final tab and gives it a separate full-width
section. An asset rebuild or browser refresh alone cannot repair the installed
field order. See [0.3.4 release notes](RELEASE_0_3_4.md).

## 1. Stage the committed app

Use a staging copy of the current site, including custom fields, workflows and print formats. Take the normal database/files backup. Deploy the `main` commit containing this patch through Frappe Cloud, then run migration/build/restart using the hosting controls. A successful GitHub commit does not deploy the site.

For a self-managed Bench, the equivalent steps after updating the app checkout are:

```bash
bench --site <staging-site> migrate
bench build --app ipsol_rfq_manager
bench --site <staging-site> clear-cache
bench restart
```

The reference source checked for this patch is ERPNext **16.61.0**, Frappe **16.62.0**. These upstream versions require Python 3.14; keep the hosting runtime aligned with the installed ERPNext/Frappe release. The offline test environment used for this patch has Python 3.12 and is not a Bench site.

### If Frappe Cloud shows Recovered

An update marked **Recovered** is not a successful installation of the new release: Frappe Cloud recovered the failed update by returning the site to the previous build. A healthy/Active site or a successful bench build does not establish that the site completed migration. See [Frappe Cloud's update status documentation](https://docs.frappe.io/cloud/public-bench-update-schedule).

Open the latest recovered update's details and migration log, and retain its error/traceback before retrying. Verify the **site's** installed app commit/version, not only the selected GitHub branch or bench build. Resolve the logged migration failure, then deploy the reviewed release and confirm a successful site update. Do not skip failing migrations to make the status appear successful.

### If Opportunity Control Center reports SQL error 1064 on 0.3.1

Version 0.3.2 fixes an empty Administrator company predicate that was wrapped as `()` inside the shipment permission query. The same shared repair covers sales activities and intercompany records. Deploy a new build containing 0.3.2, complete the normal site update, and reopen the Control Center. There is no schema change or data repair for this permission-query fix; do not remove permission hooks or broaden user permissions to work around the error. See [0.3.2 release notes](RELEASE_0_3_2.md).

## 2. Inspect the migration

As System Manager, run the read-only check:

```bash
bench --site <staging-site> execute ipsol_rfq_manager.release_checks.check
```

The same check is available from **IPSOL Management Dashboard → Deployment Check**. It reports schema availability, native mapping functions, scheduler state, activation flags, enabled Client/Server Scripts and outgoing-account company mappings. It prints no account passwords or site encryption key.

Open **IPSOL Trading** from Desk. Confirm the new records and screens are available. Assign **IPSOL Costing User** to staff preparing commercial offers; assign **IPSOL Costing Manager** to approvers and authorized intercompany coordinators. Continue using Sales, Purchase and Stock roles and the existing Company User Permissions.

## 3. Conversation cutover

In each outgoing Email Account, set **IPSOL Conversation Company** to its correct legal company. Confirm users have the corresponding outgoing account assigned. IPSOL and NIKEON accounts must not be used interchangeably. For a Lead, select **Conversation Company**.

The app preserves the existing site flags. Enable the app conversation interface only when you are ready to switch:

| Site setting | Target value | Effect |
| --- | --- | --- |
| `ipsol_customer_conversation_app` | `1` | New shared customer/supplier conversation tabs and UI |
| `ipsol_v13_customer_counters` | `1` | Event counters and periodic reconciliation; also enabled by the conversation flag |
| `ipsol_v13_order_guard` | `1` | Quantity safeguards on ordinary source-linked SO/PO as well as protected orders |
| `ipsol_free_automation` | `1` | Internal daily ToDos and reminders |
| `ipsol_daily_procurement_summary` | `1` only if wanted | Daily summary email to configured users |
| `ipsol_daily_summary_users` | List of actual ERPNext user IDs | Summary recipients; leave empty until reviewed |

After confirming the app tab works, disable only the old Client Scripts that duplicate customer/supplier conversations or the email counter list formatters. Review the exact names shown by Deployment Check. Do not disable unrelated item, tax, print or business scripts.

The new UI has no Server Script dependency. Old `sync_deal_emails` / `link_quotation_to_opportunity` Server Scripts and old counter handlers can be retired once their corresponding old Client Scripts are disabled. Do not globally enable Server Scripts for this app; `server_script_enabled=0` can remain if other apps do not require them.

The old RFQ conversation JavaScript remains in the repository as a cutover fallback and exits when the new conversation flag is on. The old copied customer script is no longer registered. Reload the browser after clearing cache.

### Existing Customer Conversation tabs

Earlier Client Scripts rendered into `custom_customer_email_threads` under an existing `custom_customer_conversation` tab. Version 0.3.1 could adopt a legacy host. Version **0.3.3** always renders inside its dedicated `ipsol_conversation_tab` → `ipsol_conversation_section` → `ipsol_conversation` block. Migration repairs its placement without renaming standard business fields or the implicit **Details** tab.

The frontend hides a recognized obsolete conversation-only tab when the new panel is ready, and redirects a recognized legacy tab bookmark to the new panel. If a legacy tab contains other business fields, it remains visible with those fields intact. Unknown or conflicting fields are preserved and reported for review. A missing or malformed dedicated block produces a migration notice instead of using the Details area.

If the form still shows **Fast Customer Email Preview**, clear cache and start a fresh ERPNext session. That old preview script is no longer registered by the app; an old form bundle, an older deployed commit, or a remaining custom script may still be providing it. The presence of emails in that preview does not establish that the app conversation interface is active.

Run **IPSOL Management Dashboard → Deployment Check** to inspect app version **0.3.4**, conversation activation and the dedicated tab/section/HTML layout. Missing or misplaced app layout fields require migration; an inactive conversation flag requires activation. A blank legacy tab is not evidence that Communication records have been deleted. Refer to [0.3.4 release notes](RELEASE_0_3_4.md).

For the 0.3.4 viewer, check a sent and a received email with a colored signature,
quotation table and inline picture. Private File images keep their existing
permission-controlled URLs. Confirm **Hide external email images** also hides
external background pictures, and that **Show Full Thread** retains the email's
styles. No new site setting or paid service is required. If Frappe had already
removed HTML, styles or MIME pictures before storing an older message, the viewer
cannot reconstruct that missing material; it preserves the available stored HTML.

The check reports Frappe's effective Server Script execution setting. An individual Server Script may still be listed as enabled when execution is disabled at the framework level. Custom RFQ-number and IMAP-fetch scripts are separate from the conversation UI; review their code before retiring them. Conversation refresh reads stored emails and does not replace incoming Email Account polling.

## 4. Procurement data that needs review

- Set the supplier's **Management Rating (0–5)** and approval/blocked state.
- On each offer, record Incoterm, named place, validity, payment terms and delivery time.
- Complete document or item technical review. Unreviewed/rejected offers cannot be used by automatic source selection.
- For legacy RFQs with ambiguous repeated items, use **Procurement → Map Opportunity Lines**.
- Enter valid currency exchange data. A missing conversion blocks comparison/creation; it is never assumed to be 1.
- Enter weight/volume when choosing those expense allocations. Use verified duty/HS rates and identify recoverable taxes.
- Set the Company's **Minimum Quotation Margin (%)** if approvals below a threshold are required.
- Review existing unsigned costings. Use a new protected costing revision for new commercial work; do not manually edit signatures.
- Confirm customer print formats show final selling prices, terms and taxes while excluding internal source/cost/margin details. Custom print formats must be reviewed on the actual site.

## 5. Intercompany prerequisites

Configure both legal companies and their currencies/accounts. The selling company's internal Customer must represent the buying company; the buying company's internal Supplier must represent the selling company. Check native allowed-company lists and addresses. Both orders retain the same transaction currency under ERPNext's native mapper. The separate reporting FX field does not override the native accounting currency rules.

Only an authorized costing manager with access to both companies can use the confidential deal screen. Orders are created as drafts, then reviewed/submitted through their existing ERPNext workflow. No accounting documents are auto-posted by the patch.

## 6. Execute the real-site test suite

On a **disposable migrated test site**, enable the normal ERPNext test runner and execute:

```bash
bench --site <test-site> run-tests --app ipsol_rfq_manager --module ipsol_rfq_manager.tests.test_workflow_integration
```

The integration tests create test business records and deliberately block outbound email. They cover the core document mapping, zero-price draft creation, price review, protected offer, Opportunity submission, partial SO/PO, draft overorder rejection, repeat request handling and attachment duplication. These tests were supplied but were not run in the offline coding environment.

Also perform these site-specific acceptance checks using controlled test addresses:

1. Open customer/supplier tabs in all 11 document types, including an old document and a submitted document. Confirm shared history, Reply/Reply All, full forwarding and attachments.
2. Receive an email; verify counters, unread changes, exclusions/restoration and matching. Test a deliberately similar RFQ number and a different company to confirm isolation.
3. Mark the same supplier Quotation Received twice; confirm one active draft and no duplicated private attachments. Save manually entered prices before checking Prices Reviewed; confirm the entries remain intact.
4. Compare at least two currencies, different UOM factors, repeated item codes, partial offers, expired offers and different Incoterms. Test 100-item bulk selection.
5. Check markup/margin examples, supplier-specific expenses, recoverable taxes, minimum-margin approval and changes after approval. Preview the actual customer PDF.
6. Submit from Opportunity under a normal salesperson and an approver workflow. Confirm native Opportunity status updates and actual allowed actions.
7. Create partial orders concurrently and attempt a second excess draft. Verify blocked excess, legitimate remaining quantities and cancellation release.
8. Verify shipment inspection/delivery gates, signed-off quantities, actual cost evidence, invoice returns and final review.
9. Verify both-company restrictions on intercompany orders/reports and ordinary sales users' inability to read private costs.
10. Verify scheduler/workers and a daily summary for one authorized test user. A queued message is not evidence of delivery.

## 7. Keep existing RFQ dispatch controls

Do not change the working dispatch quotas merely to enable new workflow screens. Existing settings remain independent:

- `ipsol_rfq_dispatch_enabled`
- `ipsol_rfq_hourly_limit` (existing default 120)
- `ipsol_domain_hourly_limit` (existing default 180)

The dispatcher retains the existing IPSOL/NIKEON sender routing, ten-row preparation batch, native Email Queue, no supplier portal user creation, and conservative retry reservation behavior. Limits cover this site, not every application sharing the provider's account.

After staging acceptance, deploy the same verified commit to production, migrate/build, apply the reviewed role/account/flag configuration, and repeat the small controlled enquiry before normal use.
