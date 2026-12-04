# Deploy and activate 0.3.0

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
