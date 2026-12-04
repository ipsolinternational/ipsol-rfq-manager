# Directory and integration guide

All application changes live in the app repository. The patch does not require pasting additional Client Scripts or editing ERPNext core files.

| Directory / file | Responsibility |
| --- | --- |
| `ipsol_rfq_manager/hooks.py` | Form/list assets, native mapper override, document validation, permissions and jobs |
| `install.py`, `*_schema.py`, `workspace.py` | Idempotent Custom Fields, internal DocTypes, roles and Desk workspace |
| `unified_conversations.py`, `conversation_policy.py` | Linked customer/supplier context, candidate matching, read/link/exclusion APIs, safe composer context |
| `customer_counters.py` | Event jobs, supplier aggregation and rotating reconciliation |
| `customer_conversations.py`, `document_conversations.py` | Compatibility entry points implemented in app code |
| `supplier_development.py` | Supplier response state, draft offer and attachment capture |
| `opportunity_procurement.py` | Demand line identity, offers, comparison, exports, quote preview/generation and revisions |
| `pricing.py` | Decimal-based allocations, markup/margin, tax/risk/commission and remaining quantities |
| `costing.py` | Signed immutable costing, minimum-margin approval, actual costs and booked profitability |
| `order_integration.py` | Native SO/PO mappers plus locked quantity reservations and source provenance |
| `control_center.py` | Opportunity overview, authorized workflow actions and customer offer preparation |
| `sales_management.py` | Activities, duplicate enquiries, revisions, customer history, stock/alternatives and acknowledgement drafts |
| `execution.py`, `operations_domain.py` | Shipment source reservations, status/inspection/delivery gates and delay calculations |
| `intercompany.py`, `operations_common.py` | Both-company permission checks, internal parties and native counterpart orders |
| `price_history.py`, `intelligence_math.py` | Historical recorded FX, stock-unit prices, median deviations and evidence-weighted scores |
| `supplier_intelligence.py` | Scorecards, capability recommendations and qualification alerts |
| `management_dashboard.py`, `reporting.py` | Permission-filtered management reporting and safe Excel/PDF output |
| `automation.py`, `workflow_assistant.py`, `daily_summary.py` | Free suggestions, deduplicated internal tasks and optional summary email |
| `release_checks.py` | Read-only deployment/legacy-script/account inspection for System Manager |
| `public/js/` | Registered Desk forms, permanent conversation tabs, comparison dialogs and management screens |
| `tests/` | Offline calculations, permission/policy, idempotence and registration/migration contract tests |
| `tests/fixtures/v16_contracts.json` | Upstream DocType field contracts from pinned ERPNext source |
| `ipsol_rfq_manager/tests/` | Bench integration tests requiring an actual disposable ERPNext site |
| `.github/workflows/validate.yml` | Continuous offline verification on pushes and PRs |

## Metadata ownership

New operational DocTypes are app-managed custom DocTypes. Their definitions are versioned in the schema modules, and their controllers are registered through `doc_events` in `hooks.py`. This supports upgrading the already-existing custom Confidential Costing and Price Intelligence records without creating conflicting standard DocTypes with the same name.

Migrations add/update app-owned definitions without deleting transactional data. Conversation fields preserve compatible existing fields. The Desk workspace is created once so subsequent migrations do not overwrite a team's edited layout.

## Business identities

- Opportunity item row ID identifies requested demand; item code alone is insufficient.
- RFQ/Supplier Quotation rows retain the demand ID; ambiguous older rows need explicit mapping.
- A confidential costing binds selected supplier item rows to exact customer Quotation item rows.
- SO rows use ERPNext `quotation_item`; PO rows use `supplier_quotation_item`, `sales_order` and `sales_order_item`.
- Supplier and customer conversation graphs remain separate. Company and party checks apply even when a legacy reference field contains an incorrect link.
- Manual conversation inclusion/exclusion is stored separately from the original email. Exclusion does not delete it.

## Integrity and privacy

Cost snapshots are signed with the site's existing encryption key. They are immutable and revised by creating a new quote/costing. Existing unsigned legacy records are marked for review/re-costing rather than silently trusted. Losing or rotating the encryption key requires a planned costing migration, just as other encrypted site data requires key management.

Saved drafts consume order/shipment capacity; relevant source rows are locked before checking allocations. This prevents two concurrent staff members from reserving more than the source quantity. Native ERPNext validation remains active.

Exports use the same permission-filtered data as their screens, escape spreadsheet formulas in external text and escape PDF HTML. Prices from different companies/stock units/document types are never silently combined into one historical trend.
