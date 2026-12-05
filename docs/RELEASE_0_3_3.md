# 0.3.3 — Approved conversation interface across sales and purchasing

The user approved the revised conversation preview on 5 December 2026 and asked
for the same interface wherever customer or supplier conversations are used.

## Coverage

| Document | Conversation tab |
| --- | --- |
| Lead | Customer Conversation |
| Opportunity | Customer Conversation |
| Quotation | Customer Conversation |
| Sales Order | Customer Conversation |
| Delivery Note | Customer Conversation |
| Sales Invoice | Customer Conversation |
| Request for Quotation | Supplier Conversations |
| Supplier Quotation | Supplier Conversation |
| Purchase Order | Supplier Conversation |
| Purchase Receipt | Supplier Conversation |
| Purchase Invoice | Supplier Conversation |

## Corrected layout

The old app tab could be inserted before standard form fields, absorbing the
Details area and inheriting native columns. The migration moves only the app's
tab, section and HTML controls into a dedicated final block. Standard field
names, labels and relative order remain intact. Customized field-order overrides
are repaired, and custom business fields formerly anchored to the misplaced
panel are reanchored without deletion. Repeat migration is idempotent.

The interface mounts only inside the verified tab/section/HTML hierarchy.
Recognized empty legacy conversation tabs are hidden and old bookmarks redirected;
tabs containing other business fields remain available. Deployment Check now
requires the dedicated section and valid layout, not only a tab and HTML field.

## Approved presentation and actions

- RFQ uses full-width expandable supplier rows with email addresses, response
  status, reply/message totals, unread indicators and Supplier Quotation links.
- Customer documents use Customer Email Thread, Internal Team Email Thread and
  Other Deal Emails, with customer RFQ and Opportunity references.
- Rich email cards preserve readable formatting and attachments. Reply, Reply
  All, Forward, latest/full thread, external-image toggle, mark unread,
  exclusions/restoration and original Communication links are supported.
- The shared composer provides company-scoped From accounts, To/CC/BCC, message,
  editable signature, safe attachment choices, selected/full history and
  document-print selection. Quotation includes Send Quotation by Email.
- Customer inquiries recognizable inside internal CRM forwards can be shown in
  the customer section while keeping the original internal message separately.
  Replies use the real source Communication ID and external customer recipient.
- RFQ unmatched/ambiguous messages have an explicit review and supplier-assignment
  group. They are not assigned or marked read merely by opening the group.
- No-reply supplier reminders require explicit selection and Send. Each supplier
  receives a separate message; fresh replies are rechecked and already queued
  suppliers are not resent after a partial failure.
- Existing Quotation Received, supplier details, response suggestions and draft
  Supplier Quotation attachment synchronization remain available.

## Loading and permissions

Headers are paged by 20, message bodies fetched in batches of at most 20, and
read-state updates sent in batches of at most 100. Every message is checked for
permission and conversation scope before a batch is returned or changed.
Customer pagination discards responses superseded by refresh. Supplier unread
badges update after read confirmation. A guarded 30-second refresh runs while
the conversation is visible and does not replace deeper paginated content,
active editors or dialogs.

Company, supplier, opportunity and document permissions continue to bound
history, attachments and sender choices. No paid API is added. No documents are
submitted and no real emails are sent during the release checks.

## Deployment

1. Deploy the `main` revision containing **0.3.3** through Frappe Cloud and
   complete the **site migration** successfully.
2. Rebuild app assets, clear the site cache and reload ERPNext. The native
   business fields remain in their existing sections; conversations occupy the
   separate tab.
3. Keep or set **`ipsol_customer_conversation_app = 1`**. The existing setting
   enables all 11 interfaces despite its historic customer-only name. The
   setting also enables conversation counters. Existing RFQ dispatch quotas and
   sending controls are independent and remain unchanged.
4. Confirm the company on each outgoing Email Account and the user's assigned
   outgoing accounts. For a Lead, select the Conversation Company.
5. Retire duplicate conversation Client Scripts after verifying the app panels.
   From the user's supplied list, these are **RFQ - Supplier Conversations**,
   **Opportunity Customer Conversation** and **Quotation Customer Conversation**.
   The app also provides list-counter formatters for the supported documents,
   so duplicate **List badges RFQ**, **List badges Opp** and **List Badges Quote**
   scripts can be retired after comparing their contents. Review Toggle Activity,
   Internal RFQ No, IMAP-fetch and unrelated tax/FBR scripts independently.
6. Run **IPSOL Management Dashboard → Deployment Check**, then check an RFQ and
   Opportunity, a submitted purchasing document and a sales document under the
   intended staff permissions. Verify incoming email, read counters, reply
   recipients, attachments and a controlled outbound message.

The app does not require Server Scripts. Keep the framework's existing Server
Script setting unless another customization requires a different setting.
Conversation refresh reads stored Communication records; incoming email polling
remains the Email Account/scheduler's responsibility.

## Validation evidence and limits

The approved 20-state preview exercised the actual UI modules with synthetic
records and mocked APIs on all 11 documents. It is design evidence, not a live
ERPNext browser or delivery test. The local test suite includes isolated schema,
permission, conversation, composer, pagination and reminder regressions. See
[VALIDATION.md](VALIDATION.md) and the commit's GitHub Actions run for results.

Production deployment and site acceptance are separate from committing the
approved source. A Frappe Cloud **Recovered** update does not establish successful
installation; confirm **Success** and installed app version **0.3.3**.
