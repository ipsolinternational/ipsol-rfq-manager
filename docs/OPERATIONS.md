# Sales, execution and intercompany operations

This part of the app adds persisted ERPNext records with normal role and company permissions. It does not post stock, submit orders, or send offers automatically.

## Sales and procurement activities

Open **IPSOL → Activities and Follow-ups** from Lead, Opportunity, Quotation, Sales Order, RFQ, Supplier Quotation, Purchase Order, or Shipment.

Create **IPSOL Sales Activity** for acknowledgements, technical clarifications, supplier/customer negotiations, follow-ups, target prices, competitor offers, submissions, acceptance, lost reasons, and supplier revisions. A task records its source document, company, party, owner, due date, discussion, commercial amounts with currency, and evidence. Each completed task retains its history. Create a new task for the next follow-up rather than reopening a completed event.

An Acceptance activity requires a submitted customer quotation. Completing Acceptance, Lost Reason, Offer Submission, or Customer Negotiation updates the internal offer stage after verifying write permission. This stage records staff's declared commercial progress; ERPNext still controls native quotation status and order conversion.

The workspace shows all permission-visible activities and offers for the Opportunity, revisions, exact duplicate customer-RFQ candidates, native customer terms, and recent orders. Duplicate matching requires the same customer, company, and full normalized customer RFQ reference; it never matches by RFQ digits alone.

**Draft Acknowledgement** on Opportunity opens the app's company-scoped native email composer. The operator reviews the recipient, sender, message, and attachments and presses Send. The app does not send this draft by itself.

**Stock and Item Alternatives** shows accessible warehouse quantities and Item lead-time days in stock UOM. Alternatives come from ERPNext's Item Alternative records and require technical/customer approval. Projected quantity is not a promised availability date.

**Create Offer Revision** creates a separate draft alternative offer and preserves the earlier offer. Sourced quotations must use **Compare and Cost → costing revision** to preserve private source provenance and obtain a fresh approval where required.

## Shipment execution

From a submitted Sales Order or Purchase Order, use **IPSOL → Plan Shipment**. The app creates a plan for the unallocated quantity. Reduce the quantities for a partial shipment. Additional plans can use the remaining quantity.

The **IPSOL Shipment** record tracks:

- Manufacturing due/completed dates and coordinator.
- Inspection status/date/agency and a documented waiver where applicable.
- The exact PO/SO item row, item, stock UOM, planned quantity, accepted quantity, and rejected quantity.
- Carrier, booking, transport mode, bill of lading, airway bill, container, tracking URL, departure, arrival, customs clearance, ETA, contractual deadline, and actual delivery.
- MTC/test certificates, inspection report, commercial invoice, packing list, shipping/customs documents, and attachment expiry dates.
- User-entered daily demurrage/penalty rates, free-storage date, penalty cap, estimated charges, and actual logistics cost evidence.

All active plans, including Delivered plans, consume order quantity. A Cancelled plan releases it. Source-row locks serialize concurrent reservations. Each row must match its order's item and stock UOM. If both SO and PO are linked, every PO row must explicitly identify the corresponding SO item. This protects repeated item codes.

Before shipping, inspection must pass or have a documented waiver. Delivery requires actual departure/delivery dates and complete accepted/rejected quantities. Delivered quantities and source references are immutable. Use native ERPNext return documents for actual returns.

**Current Delay Costs** recalculates the estimate through the actual delivery/clearance date, or through today if still open. Rates are the agreement entered by your team; the app does not determine legal or contractual rates. Shipment overview supports Excel/PDF export. Stock and accounting movement remain in Delivery Note, Purchase Receipt, Sales Invoice, and Purchase Invoice.

## IPSOL–NIKEON intercompany deals

**IPSOL Intercompany Deal** contains confidential cost inputs and is restricted to **System Manager** and **IPSOL Costing Manager**. Both companies and source/customer quotations must also be readable by the user. Standard sales/purchasing roles alone do not grant access to these costs.

Create a deal from the selling company's quotation to an internal customer representing the buying company. Select the buying company's internal supplier representing the selling company. The native customer/supplier internal-company configuration and allowed-company lists must agree.

1. Review and submit the internal customer quotation.
2. In the deal, select **Prepare Selling Sales Order**, choose the delivery date, then review and submit that native draft.
3. Select **Prepare Buying Purchase Order**, choose the required-by date, then review and submit that native draft in the buying company.

The app uses ERPNext's native intercompany mapper and validates its actual chosen counterparty. The native order pair shares one transaction currency. A separate dated reporting FX rate converts the transfer amount for management reporting. Supplier costs and costing references from the selling company are cleared from the buying PO.

The deal records each company's cost basis separately. Estimated profit appears only after **Cost Inputs Reviewed** is checked and the basis is documented; the buyer also needs its end-customer quotation in the reporting currency. These are management estimates, not consolidated statutory accounts or booked final profit. Excel/PDF reports keep each currency explicit and do not sum unlike currencies.

## Free automation

`ipsol_free_automation = 1` enables daily internal ToDo generation for due sales activities, overdue shipments, expired supplier quotations, and scheduled customer/Opportunity follow-ups. Task keys prevent duplicate tasks on scheduler retries. Assignees must be enabled users with access to the source; Administrator/Guest are not assigned business tasks. If no eligible owner is configured, no task is created.

**Free Workflow Review** on Opportunity uses stored prices/statuses, expiry, open supplier responses, and price-deviation rules to explain suggested reviews. It uses no model subscription or paid API and does not extract prices from arbitrary PDFs or email attachments.

Existing daily summary email remains controlled by `ipsol_daily_procurement_summary` and `ipsol_daily_summary_users`. Each recipient gets only their permission-visible counts; one queued summary per user/date is recorded in **IPSOL Daily Summary Log**. A queued summary is not delivery confirmation.

## Verification

The offline operations tests exercise finite arithmetic, partial reservation boundaries, inspection/delivery gates, immutability, company permissions, cost confidentiality, and URL safety. They do not replace a live Frappe test.

The repository also includes `ipsol_rfq_manager/tests/test_workflow_integration.py` for a disposable migrated ERPNext v16 site. It exercises Opportunity → RFQ → zero-price draft Supplier Quotation → manual price review → costed customer offer → submit through Opportunity → partial SO/PO, plus idempotent quotation creation and private attachment copying. All outbound email calls are blocked in the test. Run it with Bench after migration; this suite must be recorded as unexecuted until it actually passes in that environment.
