# 0.3.0 — Integrated procurement and operations patch

Date: 4 December 2026.

This release consolidates the earlier isolated procurement/conversation patches into app modules, migrations and form interfaces. Its numbered scope is documented in [FEATURE_MATRIX.md](FEATURE_MATRIX.md).

## What changed

- One application-owned conversation implementation for eleven ERPNext DocTypes, replacing the need for pasted customer scripts after cutover.
- Safe company/party/reference matching, context-specific exclusions, full forwarding, supplier response tiles, private supplier offer capture and synchronized counters.
- Exact Opportunity demand identifiers through multiple RFQs, bulk supplier selection, compliant normalized comparison and structured landed costing.
- Immutable signed costing, request idempotency, gross-margin/markup arithmetic, minimum-margin approvals and reviewed customer quotation submission.
- Quantity-aware native order mapping that supports partial orders while reserving saved drafts and preventing oversubscription.
- Persistent sales/procurement activities, shipment records/documents, intercompany deals and daily rule-based tasks.
- Historical supplier quote/purchase analysis, qualifications, scorecards, management dashboard and Excel/PDF exports.
- Read-only deployment diagnostics, Desk workspace and an executable migration/activation guide.

## Important fixes from integration review

- Correct ERPNext v16 RFQ → Supplier Quotation mapper and preserved native source row fields.
- Native price-list defaults are cleared only when the generated supplier draft is first created; later saved staff prices are preserved.
- Reply All uses the selected message's participants, never an unrelated whole-deal address union.
- A legacy Opportunity marker cannot override another company's actual email context.
- Company-less Lead history cannot traverse into unrelated company enquiries.
- Repeated item codes do not silently merge demand rows; alternate-UOM coverage uses the Item conversion factor.
- Cross-currency bulk selection uses converted landed stock-unit rate, not raw prices.
- Preview API declares explicit arguments to avoid the native RPC `cmd` field leaking into calculation keyword arguments.
- Frappe v16 permission hooks use the correct `ptype` argument and return `True` after their additional checks pass.
- Existing unsigned costings are explicitly flagged for re-costing; they are not automatically endorsed with a new signature.
- Supplier technical/quality metrics use reviewed evidence, distinct response cases and unit-safe denominators.

## Compatibility and activation

The app version is **0.3.0**. Earlier conversation release labels such as V13/V14 were discussion labels and were not the Python package version. This patch updates both package version declarations consistently.

The app remains compatible with the existing dispatch controls and company routing. Existing activation flags are not silently changed. New conversation UI needs its cutover flag; free daily tasks and summary email each have their own flags. Internal DocTypes are migrated from versioned schema code. No ERPNext core files are changed.

## Validation record

The development checks cover calculations, policy/permission boundaries, request replay, source mapping, quantity reservations, attachment duplication, migration idempotence, hidden print metadata and registered hook/assets. Python static checks and JavaScript syntax checks are included in CI.

A separate three-test Bench suite covers real native document creation and mapping on a disposable migrated ERPNext site. It is provided but has not been run in the offline environment. Real mailboxes, browser interactions, concurrent database transactions, PDF output, tax templates and local role/workflow customizations still require the staging acceptance run. These are explicit deployment gates, not evidence that code has already been exercised in production.
