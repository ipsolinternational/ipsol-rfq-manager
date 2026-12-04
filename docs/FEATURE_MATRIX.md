# 100-feature implementation map

This map describes executable app code and native ERPNext integrations in 0.3.0. **App** means a screen/API/validation or persisted record is implemented. **Native + app** means the app links and safeguards the existing ERPNext operation. Neither label claims that production deployment or live integration testing has already passed. Feature 25 is an explicit real-site validation gate, with executable tests included.

Paths below are relative to `ipsol_rfq_manager/` unless prefixed `tests/`.

## Unified conversations and core procurement — 1–25

| # | Feature | Delivery / source |
| --- | --- | --- |
| 1 | Permanent customer conversation tabs | App: `conversation_schema.py`, `public/js/unified_conversations.js`; Lead/Opp/Quotation/SO/DN/SI |
| 2 | Permanent supplier conversation tabs | App: same interface on RFQ/SQ/PO/PR/PI; RFQ supplier tiles |
| 3 | Shared linked-document history | App: `unified_conversations.py`; separate customer and supplier relationship graphs |
| 4 | Conversation Server Script logic moved to app | App: matching/sync/link/read APIs and compatibility wrappers; new UI needs no Server Script |
| 5 | Customer RFQ reference matching | App: full reference + party + company, unique automatic match, ambiguity review |
| 6 | Supplier RFQ matching | App: exact RFQ reference + supplier/address evidence and company; manual supplier reassignment |
| 7 | Complete scoped offer attachment capture | App: `supplier_development.py`; accessible supplier-thread files on draft SQ; deduplicated |
| 8 | Synchronized unread/today counters | App: `customer_counters.py`, `conversation_list.js`; all 11 docs |
| 9 | Live conversation refresh | App: guarded 30-second UI refresh, lazy bodies and event notifications |
| 10 | Manual link/unlink/reassign | App: scoped link/exclude/restore and supplier reassignment; original Communication retained |
| 11 | Persistent exclusion/restoration | App: IPSOL Conversation Link with supplier/deal scope and audit reason |
| 12 | Forward full visible conversation and attachments | App + native composer: validated company sender, safe message content and reviewed recipients |
| 13 | Shared procurement access | App: `opportunity_procurement.js` on Opp/RFQ/SQ/Quotation/SO/PO/private costing |
| 14 | Select whole supplier offer | App: supplier filter and Select All from Supplier; exact demand/source rows |
| 15 | Lowest comparable item selection | App: technical/validity/supplier gates, normalized stock-unit price and common trade terms |
| 16 | Rated supplier recommendation | App: explained price/rating ranking; no unrated supplier silently treated as highly rated |
| 17 | Technical comparison | App: per-document/per-line review, deviation, manufacturer/origin/alternative/MOQ |
| 18 | Cross-currency comparison | App: explicit target currency/date/FX, recorded audit snapshot, missing-rate failure |
| 19 | Price deviation warnings | App: comparable offer median and historical median alerts |
| 20 | Submit customer offer from Opportunity | Native + app: `control_center.py`; authorized workflow actions, native status update, print/email preparation |
| 21 | Confidential costing revisions | App: signed immutable snapshot, revision links and fresh approval |
| 22 | Supplier source carried through SO/PO | Native + app: exact native source row references and locked quantity reservations |
| 23 | Supplier Price Intelligence screen | App: multi-item quotation and purchase history with filters |
| 24 | Price history PDF | App: `price_history.py`, `reporting.py`; PDF and Excel from same visible data |
| 25 | Complete ERPNext v16 integration verification | **Runtime gate:** offline policy/schema tests run; three executable Bench workflow tests supplied, live staging/browser/concurrency tests still must run |

## Advanced procurement — 26–40

| # | Feature | Delivery / source |
| --- | --- | --- |
| 26 | BOQ coverage | App: Opportunity Control Center shows covered/partial/missing exact demand rows |
| 27 | Partial supplier offers | App: selected quantities and optional split sourcing capped by original stock quantity |
| 28 | Technical deviation sheet | App: item deviation fields included in comparison/export |
| 29 | Brand/manufacturer review | Native brand plus app offered manufacturer; comparison fields |
| 30 | Country of origin | App: SQ item Country link and comparison/export |
| 31 | Alternative offers | Native + app: supplier alternative reference; ERPNext Item Alternative/Quotation revision review |
| 32 | Minimum order quantity | App: SQ line MOQ and selection validation |
| 33 | Delivery comparison | App: quoted delivery text/days alongside commercial comparison |
| 34 | Payment term comparison | Native + app: template values included in offers and comparable group identity |
| 35 | Incoterm cost normalization | App: costed Incoterm/destination and user-entered additional landed expenses; no guessed obligation costs |
| 36 | Offer validity | App: expiry checks at selection and final customer quotation submission |
| 37 | Supplier negotiation history | App: IPSOL Sales Activity supports supplier negotiation with price/currency/evidence |
| 38 | Supplier follow-up automation | App: due supplier/clarification activities generate internal ToDos; reviewed composer for external messages |
| 39 | Clarification tracker | App: Technical Clarification activity with source/party/owner/due date and completion |
| 40 | Supplier quotation revisions | App: separate draft revision, audited source link, superseded offer exclusion |

## Advanced costing and profit — 41–55

| # | Feature | Delivery / source |
| --- | --- | --- |
| 41 | Per-supplier landed expenses | App: expense lines restricted to selected supplier or shared allocation |
| 42 | Allocate by value/quantity/weight/volume | App: Decimal allocation, residual conservation, missing weight/volume rejection |
| 43 | HS/duty estimates | App: HS field and user-verified duty percentage; no automatic legal classification/rate determination |
| 44 | Recoverable/nonrecoverable taxes | App: recoverable cash outlay separate from landed profit cost |
| 45 | Banking and FX charges | App: banking expense and explicit source/company FX snapshots |
| 46 | Contingency and exchange risk | App: selected risk percentage in landed cost preview/snapshot |
| 47 | Commission | App: commission on net sales in forward/reverse calculations |
| 48 | Item markup/gross margin | App: 10–100 markup presets, custom value and line overrides; true gross-margin formula |
| 49 | Cost/profit preview | App: source, landed cost, selling unit price, totals and net margin before draft creation |
| 50 | Minimum-profit approvals | App: Company minimum margin, costing-manager decision and current-quotation fingerprint |
| 51 | Discount impact | App: discount-aware net margin; changed prices/discounts invalidate required approval |
| 52 | Costing audit and revisions | App: HMAC snapshot integrity, versions, source rows, FX date, approval user/time/reason |
| 53 | Reverse target-price calculator | App: maximum landed cost for target sale/profit/commission |
| 54 | Estimated versus actual landed costs | App: IPSOL Actual Cost, evidence documents, conversion, recoverable tax separation |
| 55 | Final management profitability | App + native invoices: submitted SI/returns, actual recorded cost evidence, fully invoiced/closed SOs and manager completeness review; not a GL P&L replacement |

## Sales management — 56–70

| # | Feature | Delivery / source |
| --- | --- | --- |
| 56 | Customer acknowledgement | App: reviewed company-scoped email draft and acknowledgement activity |
| 57 | Duplicate enquiry detection | App: same company/customer/full normalized RFQ reference candidates |
| 58 | Customer offer revisions | Native + app: separate commercial drafts; protected costed offers require a costing revision |
| 59 | Stock/lead-time alternatives | Native + app: permission-visible Bin quantities, Item lead time and Item Alternative records |
| 60 | Multiple offers per Opportunity | Native + app: Control Center/workspace lists all accessible active offers and revisions |
| 61 | Offer submission tracking | App: dated Offer Submission activity and internal offer stage |
| 62 | Customer follow-ups | App: date/assignee/tasks and reviewed conversation actions |
| 63 | Customer negotiation | App: persistent negotiation activity, amount/currency/reason/attachment |
| 64 | Customer target price | App: target fields/activity plus protected reverse pricing calculator |
| 65 | Acceptance | App: acceptance evidence requires submitted quotation; native SO conversion follows review |
| 66 | Lost reason | App + native: completed loss activity requires reason; native Lost controls remain available |
| 67 | Competitor pricing | App: competitor, price/currency/evidence in scoped activity |
| 68 | Customer purchase history | Native + app: accessible customer sales orders/invoices and terms |
| 69 | Customer payment terms | Native + app: customer/native quotation terms displayed and retained |
| 70 | Employee work overview | App: management dashboard owner/Employee filter and assigned ToDo/activity work |

## Order execution and shipments — 71–85

| # | Feature | Delivery / source |
| --- | --- | --- |
| 71 | Customer-to-supplier order links | Native + app: exact SO/PO rows and confidential supplier-source mapping |
| 72 | Multiple and partial supplier POs | App: remaining quantity calculation, draft reservations, source locks and cancellation release |
| 73 | Manufacturing progress | App: IPSOL Shipment stage and manufacturing due/completed fields |
| 74 | Readiness tracking | App: Ready for Inspection/Ready to Ship stages and coordinator |
| 75 | Inspection | App: inspection status/date/agency and justified waiver; shipping gate |
| 76 | MTC and quality documents | App: shipment documents table with attachments, types, expiry and evidence |
| 77 | Commercial invoice/packing list evidence | Native + app: typed shipping attachments; actual invoices remain native ERPNext documents |
| 78 | Shipment booking | App: booking/carrier/transport and Booked stage |
| 79 | Tracking | App: validated HTTP(S) tracking URL, dates and stages |
| 80 | BL/AWB/container | App: dedicated shipment identifiers |
| 81 | ETA/actual delivery | App: expected/actual dates and immutable completed quantities |
| 82 | Customs clearance | App: clearance stage/date and customs document attachments |
| 83 | Demurrage | App: entered free-storage date/rate and elapsed-day estimate |
| 84 | Delivery deadlines | App: contractual due date, overdue view and internal reminders |
| 85 | Penalties | App: entered daily contractual rate, cap and actual-delivery cutoff |

## Supplier intelligence — 86–100

| # | Feature | Delivery / source |
| --- | --- | --- |
| 86 | Historical supplier quotes | App: submitted quotation item history, supplier/date/company filters |
| 87 | Historical purchase prices | App: submitted PO item prices alongside clearly labelled quotation history |
| 88 | Item price trends | App: prior median, latest/lowest, sample count and deviation by company/stock UOM/source type |
| 89 | Response rate | App: RFQ responses; administrative Invalid Email/Do Not Contact are not supplier replies |
| 90 | Quotation success | App: submitted quotations with linked awarded purchase orders, explicit denominator |
| 91 | Technical acceptance | App: compliant versus reviewed supplier lines; unreviewed excluded |
| 92 | On-time delivery | App: visible receipt dates vs PO due dates; completed shipment evidence for drop-ship rows without receipt evidence |
| 93 | Quality performance | App: accepted/rejected percentages per receipt/shipment line; unlike UOM quantities kept separate |
| 94 | Reliability score | App: documented evidence-weighted response/technical/delivery/quality/management score and coverage |
| 95 | Supplier recommendations | App: demonstrated item history and explicitly verified capability coverage, management rating |
| 96 | Capability matching | App: IPSOL Supplier Capability with verified Item/Item Group, manufacturer/brand and notes |
| 97 | Email health | App: address/status/dispatch preparation evidence; queued does not mean delivered; no invented bounce/delivery confirmation |
| 98 | Certificate expiry | App: dated Supplier Certificate records and upcoming/expired dashboard review |
| 99 | Approval/blacklist | Existing + strengthened app: Supplier verification/disabled/prevent-RFQ state enforced in selection and final sourcing checks |
| 100 | Supplier scorecard | App: detailed evidence metrics/samples with Excel/PDF export |

## Additional modules

| Module | Delivery |
| --- | --- |
| Opportunity Control Center | App: demand coverage, offers, costings, quotations/authorized actions, orders, shipments, activities and intercompany links |
| IPSOL–NIKEON intercompany | Native + app: private both-company deal, validated internal parties, separate costs/reporting FX/profit, sequential reviewed draft SO/PO |
| Management dashboard | App: company/employee/customer/supplier/item-group/date filters, permission-scoped stage totals and Excel/PDF |
| Free intelligent automation | App: transparent rules, review suggestions, deduplicated internal tasks and optional user-scoped daily summary; no paid API |
| Permanent navigation | App: IPSOL Trading Workspace and shared Procurement / IPSOL form menus |

## Deliberate operational boundaries

Attachment OCR/LLM price extraction and a Claude integration remain the user's separate future plan. Current price entry is reviewed by staff; analysis operates on entered ERP records. Statutory tax rates, carrier tracking feeds and GL postings are not inferred. Shipment tracking does not replace Delivery Note/Purchase Receipt/accounting records. All external offer messages are reviewed through the composer. Production readiness requires the actual staging gate in [DEPLOYMENT.md](DEPLOYMENT.md).
