# Marketing (v0.18.0)

Workspace **Marketing** groups everything below.

## Campaign (Marketing Campaign)
One record per campaign, e.g. "Dec-2026 Customer Visit Week". The form shows a live dashboard:
visits (End Users / EPCs, new companies), key persons met, thank-you emails and follow-ups
sent, replies, inquiries and conversion, a per-day table, every visit with its status and next
follow-up, visits still waiting for the thank-you email, and the **EPC project pipeline**
(project, end client, stage, expected RFQ date, our scope).

## Visit report (Customer Visit)
After each meeting (phone or laptop): campaign, existing customer or new prospect, key persons
(name, designation, email, mobile; main contact goes in To, others in CC), discussion points,
products of interest, requirements, profile book handed over, next action.

* **Customer type** comes from the customer group (EPC & Engineering Contractors -> EPC,
  Industrial End Users / Government / Services -> End User); set it yourself for a prospect.
* **EPC** visits record upcoming projects; **End User** visits record next shutdown, critical
  spares, rate-contract possibility and vendor registration.
* Saving creates/links a Contact for every person with an email and prepares the thank-you
  email from the matching template. Check / edit it, then **Send Thank-you Email**
  (from the Marketing Settings mailbox, company profile + line card attached).
* Follow-ups go out automatically on day 3, 7, 14 and 30 (Marketing Settings) at 10:00,
  Mon-Sat, as replies in the same email thread, with different wording for End Users and EPCs.
  They stop by themselves when anyone from that company replies, or an Opportunity is
  created for the customer. After the last one, the visit owner gets a to-do to call.
* Buttons: Create Customer (prospect), Inquiry Received (creates the Opportunity),
  Stop / Resume Follow-ups.

## Bulletin (Marketing Bulletin)
Monthly "IPSOL Update": opening message, ready-stock table, principal news, recent supply,
technical tip and an RFQ button. Audience: all customer contacts, End Users only, EPCs only,
one campaign's contacts, or selected customers. **Send me a Test** first, then **Send to
Customers**: emails go out a few every 5 minutes (Mon-Sat 9-18, limit per hour in settings),
each personalised with an unsubscribe link (Contact "Unsubscribed" is respected).

## Templates
Email Templates "IPSOL Visit - Thank You - End User / EPC" and
"IPSOL Visit - Follow-up 1..4 - End User / EPC" (Jinja: greeting, organization, visit_date,
discussion, interests, requirements, projects, next_shutdown, rfq_email, principals, brand).

## Deleting an inquiry (Opportunity)
Delete (form button "Case > Delete Inquiry (duplicate)" shows what will go, or the normal
Delete / list bulk delete) removes the inquiry's emails (an email that also belongs to another
inquiry or RFQ is kept there), conversation links, read marks, queued deliveries, to-dos,
comments, attachments, its RFQs, supplier quotations, costing / landed cost sheets and
quotations (submitted ones are cancelled first) and the case number. A submitted order,
invoice, payment, journal or other accounting document on the case blocks the delete until it
is cancelled; if cancelled accounting entries still carry the case number, the Trade File is
kept (marked "Deleted Inquiry") and only unlinked.
