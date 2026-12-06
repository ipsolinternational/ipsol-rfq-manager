# Staging acceptance plan — must be completed before production deployment

Record screenshots, RFQ IDs and email Queue/Communication IDs for each test. Use one nonproduction IPSOL company and one nonproduction NIKEON company; use test accounts and supplier records.

## A. Installation and schema

- [ ] Backup staging DB/files, confirm Frappe and ERPNext major version 16.
- [ ] Install app and run migrate; no TypeError, missing DocType or schema errors.
- [ ] Confirm original Opportunity/RFQ/Communication Custom Fields are reused; no duplicates.
- [ ] Confirm Company FBR and Sales Invoice FBR fields, tax integration, other third-party modules and original Details/Items remain unaffected.
- [ ] Confirm app's sending switch is OFF after installation.
- [ ] Confirm system can be migrated twice without additional duplicate fields/DocTypes.

## B. CRM intake

- [ ] Forward enquiry to IPSOL CRM inbox, wait for native email import; exactly one Opportunity created and round-robin assigned.
- [ ] Repeat using NIKEON CRM inbox; opportunity company and team routing correct.
- [ ] Open Opportunity Customer Conversation and see original forwarded message and internal instruction.
- [ ] Enter customer RFQ number and deadline; old customer messages with exact RFQ and related Message-ID are linked.
- [ ] Similar references for a different customer or other company are NOT auto-linked.
- [ ] Incoming replies update customer unread/today counters and Needs Reply.
- [ ] Reply, Reply All, Forward, company sender, To/CC, attachments and signature work.
- [ ] Render an HTML email with tables, bold/colour, inline images, logo and long signature; no script execution or remote-image tracking by default.

## C. Supplier master and selection

- [ ] Test primary and additional supplier groups with duplicates rejected.
- [ ] Fetch one, three and ten groups, two countries, business types, verification; exclude blocked and permanent reject.
- [ ] Test 500+ supplier candidate fetch without duplicate records and without form freezing.
- [ ] Edit classification and reason from supplier conversation tile, verify Supplier master/audit.

## D. Portal-free controlled sending (CRITICAL)

- [ ] Initial RFQ send to two test suppliers: correct company sender, subject and formatted body.
- [ ] Confirm no new Website User created and no supplier welcome email queued; make SQL/UI before/after snapshots.
- [ ] Confirm no supplier portal link/password prompt in message.
- [ ] With sending paused, submit an RFQ; deliveries remain Pending and no email is sent.
- [ ] With sending enabled, submit one 20-supplier RFQ; each gets a separate email.
- [ ] Test 120/hour RFQ recipient and 180/hour app-controlled domain quotas using a simulated clock/controlled queue.
- [ ] Confirm customer replies use remaining domain quota and take priority over bulk mail.
- [ ] Re-click native “Send Emails to Suppliers”; no duplicates, no Website Users.
- [ ] Test a permanent 550 failure and temporary SMTP error; no silent duplicate delivery.

## E. Supplier Conversations and reminders (CRITICAL)

- [ ] 20 suppliers on RFQ; exactly 20 tiles.
- [ ] If two suppliers reply (two messages from one, one from another), dashboard = 2 suppliers responded / 3 incoming emails.
- [ ] New unread reply tiles sort above nonreplied suppliers.
- [ ] One email reply from supplier stops all later no-response reminders, regardless of body/status.
- [ ] Initial SMTP sent timestamp + Day 3 -> Reminder 1 to zero-reply suppliers only.
- [ ] Day 7 -> Reminder 2 to still-zero-reply suppliers only.
- [ ] No third reminder ever.
- [ ] Ambiguous sender/reply chain placed in manual review or held for safety.
- [ ] Test invalid email, bounced email, closed/cancelled RFQ, disabled supplier and manual reminder hold.
- [ ] Mark Quotation Received: creates draft Supplier Quotation with exact RFQ items, zero initial rates and matching company/supplier; repeat action -> same draft, no duplicate.
- [ ] Supplier quotation PDF/attachments linked to draft and full HTML visible in tile.

## F. Dashboards and assignments

- [ ] Opportunity dashboard due today/overdue counts match saved customer quotation deadlines.
- [ ] RFQ dashboard CST due today/overdue counts match actual source field.
- [ ] Push to Team creates native ToDo with correct reference, assignee, due date; no duplicate ToDo.
- [ ] Ready for Review/Approved updates CST status.
- [ ] Permission test: ordinary assigned user vs Sales Manager, Purchase Manager, System Manager; cross-company data leakage forbidden.

## G. Final go/no-go

Staging results, logs and screenshots reviewed by owner. Only after approval enable controlled dispatch on production. Keep the backup and rollback plan documented. No production deploy from this package is authorized merely because files compile.

- [ ] Verify RFQ Email Dispatch Status displays delivery rows, pending/sent/errors and disabled-sending warning.
- [ ] Set response status manually with no incoming supplier email: zero-reply reminder still eligible unless manually held; any actual reply stops it.
- [ ] Count failed and rejected app SMTP attempts against the hourly reservation window; no retry storm.

## H. v0.2 regression — conversation integrity and tile usability

- [ ] Customer RFQ number subject-only, body-only, internal staff forward, original customer email and Message-ID reply children all auto-link after background indexing.
- [ ] RFQ identifier in subject, body and replies auto-indexes the correct supplier; an ambiguous address/reference remains Review and does not leak into another supplier or company.
- [ ] Unlink one email in Opportunity and one in RFQ, wait for scheduled backfill, and confirm neither returns until explicitly restored; original Communication remains in ERPNext.
- [ ] Supplier tiles sort newest received replies first, show all 500 without Show More, and filter by supplier/email and response status.
- [ ] Verify Supplier Quotation number in collapsed tile header, response status top-right, unread bottom-right; clicking opens the correct draft.
- [ ] After an incoming reply, the active list-view counters update; standard ERPNext status is unchanged. Check shared-team list unread semantics and per-user tile unread separately.
- [ ] Manual zero-reply reminder for one and all suppliers: initial email must be Sent, no received replies, no more than two total; 24-hour spacing between manually triggered stages; application quota enforced.
- [ ] Company sender: IPSOL proc@ipsol-intl.com, NIKEON proc@ngt-fzco.ae, with correct Email Account/company mapping. Cross-company sender choices are rejected.
- [ ] Supplier has primary + ten additional Supplier Groups. Fetch 11 selected groups, Poland + Italy, 10-country maximum, no duplicated suppliers.
