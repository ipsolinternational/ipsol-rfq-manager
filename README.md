# IPSOL RFQ Manager 0.3.4

An integrated ERPNext v16 workflow for IPSOL / NIKEON: customer enquiry → supplier conversations and RFQs → supplier offer entry → comparison and private costing → customer quotation → orders → shipment and profitability review.

The 0.3.0 patch supplies backend modules, app-owned form interfaces, metadata migrations, permission controls, a Desk workspace, free rule-based automation and regression tests. It does not require a paid AI API. The previous RFQ dispatch/throttling implementation remains in place.

Version **0.3.1** repairs incompatible legacy read-status values before schema migration, fixes the transition from legacy customer conversation fields to the app interface, and makes activation/migration problems visible. See the [migration and conversation repair notes](docs/RELEASE_0_3_1.md).

Version **0.3.2** fixes the empty Administrator company-permission predicate that prevented Opportunity Control Center from loading shipments and could affect sales activities and intercompany records. Existing company and linked-document restrictions remain enforced. See the [permission-query repair notes](docs/RELEASE_0_3_2.md).

Version **0.3.3** implements the customer-approved conversation design across all 11 sales and purchasing documents. Standard **Details** and business fields are preserved; conversations use a dedicated full-width tab. Supplier rows expand into rich email cards, and customer mail retains Customer, Internal Team and Other sections. The shared composer includes editable signatures, attachments and selected/full-thread controls. See the [approved conversation release notes](docs/RELEASE_0_3_3.md).

Version **0.3.4** preserves the available original email design in every conversation: embedded styles, colors, fonts, tables, logos and pictures. Sent and received messages use an isolated email viewer within the approved cards. Attached pictures display automatically; external pictures are shown by default with a per-message hide/show control. Existing Details tabs, conversation actions and outgoing-message sanitization are preserved. See the [formatted email release notes](docs/RELEASE_0_3_4.md).

**Validation status:** offline calculations, policy boundaries, migration structure and asset registration are tested. Native APIs and field names were checked against ERPNext **16.61.0** (`d770a3a62e21113b61c0c9fb932ad5ee236b74ef`) and Frappe **16.62.0** (`3a3434b95006c233d69641258436151c1b7a244c`). Live database migration, browser operation, PDF rendering, account routing, and full ERPNext integration must pass on the target staging site. Do not describe this as a production-validated release solely because CI is green.

## Start here

- [Deployment and activation](docs/DEPLOYMENT.md)
- [100-feature implementation map](docs/FEATURE_MATRIX.md)
- [Sales, shipment and intercompany guide](docs/OPERATIONS.md)
- [Architecture and directories](docs/ARCHITECTURE.md)
- [Approved conversation interface release notes](docs/RELEASE_0_3_3.md)
- [Permission-query repair release notes](docs/RELEASE_0_3_2.md)
- [Migration and conversation repair release notes](docs/RELEASE_0_3_1.md)
- [Integrated workflow release notes](docs/RELEASE_0_3_0.md)

After migration, open the **IPSOL Trading** Desk workspace. It links the existing ERPNext documents and these internal records/screens:

| Screen / record | Purpose |
| --- | --- |
| Opportunity → Procurement → Control Center | BOQ coverage, RFQs, offers, workflow-aware quotation submission and linked execution |
| Procurement → Compare, Cost and Create Offer | Supplier filters, bulk/lowest/recommended selections, currency, expenses and profit |
| IPSOL Confidential Costing | Immutable supplier source and cost snapshot, approvals and profitability |
| IPSOL Actual Cost | Evidence-backed actual expenses and purchase costs |
| IPSOL Supplier Price Intelligence | Multi-item historical supplier quote/purchase prices, trends and Excel/PDF |
| IPSOL Supplier Intelligence | Supplier response, technical, delivery and quality evidence |
| IPSOL Supplier Certificate / Capability | Qualification expiry and explicitly verified product scope |
| IPSOL Sales Activity | Acknowledgements, clarification, negotiation, follow-up, submission and outcomes |
| IPSOL Shipment | Partial shipment reservations, inspection, documents, dates and delay estimates |
| IPSOL Intercompany Deal | Reviewed native intercompany draft orders and separate company estimates |
| IPSOL Management Dashboard | Permission-scoped company, employee, customer, supplier, product and date views |

## Conversation coverage

Customer Conversation appears on **Lead, Opportunity, Quotation, Sales Order, Delivery Note and Sales Invoice**. Supplier Conversation appears on **RFQ, Supplier Quotation, Purchase Order, Purchase Receipt and Purchase Invoice**.

The new UI uses application APIs, shared relationship history, paged headers, batched message bodies, attachments, Reply/Reply All/Forward, company-scoped sender selection, candidate linking, scoped exclusions and synchronized team counters. It is enabled with `ipsol_customer_conversation_app=1`; existing sites retain their cutover control. Company-less Leads need a Conversation Company before reference matching. Ambiguous references remain for review rather than being silently assigned. RFQ includes explicit unmatched-email review and no-reply reminder selection; reminders are separately addressed and queue only after Send.

Marking a supplier **Quotation Received** reuses or creates a draft Supplier Quotation and copies accessible, explicitly scoped supplier attachments. Native price-list defaults are cleared on creation only. Staff enter prices, review them and submit. Purchase/supplier attachments are not copied into customer quotations.

## Costing and order rules

Select all eligible rows for one supplier, choose individual sources, or select lowest comparable/recommended offers. Comparison requires matching stock unit, Incoterm, destination and payment terms; technical compliance, validity and supplier approval also matter. Repeated item codes retain exact Opportunity line identifiers. Legacy ambiguous lines have an explicit mapping action.

Markup is profit divided by cost. Gross margin is profit divided by selling revenue. The dialog supports 10–100% markup presets and per-row overrides; a 100% gross margin is mathematically invalid and rejected. Landed expenses can be shared or supplier-specific and allocated by value, quantity, weight or volume. Recoverable taxes are separately tracked. Duty estimates, risk and charges are user-entered business assumptions, not statutory calculations.

Cost and source detail remains in the permission-protected costing record. Customer rows contain selling prices. Custom costing/source links are hidden from standard print output. Existing custom print formats still need a real preview during activation.

Saved draft and submitted orders reserve source quantities; cancellations release them. Partial and multiple orders are allowed within the approved quantities. Exact supplier quotation and sales-order row links prevent sourcing from the wrong vendor or repeated item line.

## Roles and company access

**IPSOL Costing User** prepares/reviews private costings. **IPSOL Costing Manager** additionally approves low margins and completes actual-cost review. Assign these explicitly to authorized staff. System Manager remains supported. Ordinary sales roles do not automatically receive private costs.

Intercompany deals require a costing manager plus access to both companies and their source documents. Shipment and activity records also enforce linked-document access. Standard ERPNext roles, company User Permissions, native workflows, taxes and stock/accounting controls remain authoritative.

## Automated work

- Existing RFQ queue preparation: every minute when dispatch is enabled.
- Communication/reference/read events: counter reconciliation after commit.
- Rotating counter reconciliation: every 30 minutes.
- Open conversation view: guarded 30-second refresh.
- Daily optional internal tasks: due follow-ups, overdue execution and expired offers.
- Daily optional procurement email summary: one queued summary per configured user/date.

AI-labelled suggestions here are transparent rules. They do not call Claude, OpenAI, OCR or another paid API, and do not promise to extract arbitrary attachment prices automatically.

## Developer checks

```bash
python -m unittest discover -s tests -v
python -m compileall -q ipsol_rfq_manager
ruff check --select F ipsol_rfq_manager tests
node --test tests/js/*.js
```

Check JavaScript with `node --check`. GitHub Actions runs the offline suite. The separate real-site suite is under `ipsol_rfq_manager/tests/test_workflow_integration.py`; run it only on a migrated disposable ERPNext test site as documented in the deployment guide.
