# Conversation interface review — 5 December 2026

**Status: design approved by the user on 5 December 2026 for implementation
across all conversation screens.** The approved change is packaged as release
0.3.3. The starting revision is
`dfa7ed9515bcc05667ec549532ac56e81d4c2669` (app 0.3.2).

## Requested outcome

Use the attached original supplier V10 and customer conversation client scripts
as the visual and interaction reference. Keep standard ERPNext field and tab
wording. Display conversations in their own full-width tab instead of occupying
or renaming Details. Present all affected screens before committing.

## Document coverage

| Documents | Dedicated tab |
| --- | --- |
| Lead, Opportunity, Quotation, Sales Order, Delivery Note, Sales Invoice | Customer Conversation |
| Request for Quotation | Supplier Conversations |
| Supplier Quotation, Purchase Order, Purchase Receipt, Purchase Invoice | Supplier Conversation |

The schema repair moves only the three application panel controls into a final
tab with a dedicated single-column Section Break. It also repairs a customized
`field_order` override and reanchors ordinary fields formerly attached to the
misplaced panel. Existing business field names, labels and relative order are
preserved. A conflicting same-name business field is preserved and produces a
missing-layout notice rather than being overwritten. The frontend mounts only
when its HTML field, section and tab have the expected containment.

Legacy conversation HTML is hidden only in a recognized legacy conversation
tab. A legacy tab containing any other business field is retained. Turning off
the application interface restores prior visibility and removes its listeners.

## Supplier interface

- Full-width stacked expandable supplier rows, following the supplied script.
- Supplier name and email, reply totals, message totals, unread indicators,
  response status and linked draft/submitted Supplier Quotations.
- Search by supplier/email, filter by response, unread-only view and Collapse all.
- Rich email cards, newest first, with sender/date/subject, To/CC details,
  Received/Sent status, Reply, Reply All, Forward and direct attachment links.
- Latest-message/full-thread toggle and explicit external-image display toggle.
- Existing Quotation Received, response update, supplier details, attachment
  synchronization and response-analysis actions retained.
- Separate Unmatched / Ambiguous Emails review group. Assignment requires an
  explicit supplier selection; opening the group does not assign or mark mail read.
- No-reply reminder dialog. Explicit Send queues a separate email for each
  selected eligible supplier. Eligibility is checked again immediately before
  processing; completed suppliers cannot be resent after a partial failure.

## Customer interface

- Customer Email Thread (Inquiry, Clarifications & Quotation).
- Internal Team Email Thread (Forwards to CRM & Team).
- Other Deal Emails.
- Customer RFQ and Opportunity references, full From/To/CC/date information,
  role labels, rich message bodies, attachments and thread controls.
- A recognizable external inquiry inside an internal CRM forward can appear as
  an extracted customer inquiry while the real internal message remains in the
  internal group. Replies retain the real source Communication ID and target
  the external customer. Internal introductions are omitted from external history.
- Quotation includes Send Quotation by Email with document-print selection.
  This action prepares/sends an email; it does not submit the Quotation document.

## Composer and loading behaviour

The composer includes From, To, CC, BCC, Subject, rich Message, an editable
account Signature, safe attachment choices, selected-email history, optional
entire conversation history and document-print controls. The default is the
selected email's thread; the entire history requires selection except when the
user explicitly chooses Forward conversation. Sender options are intersected
with the user's company-scoped outgoing accounts. Known internal-forward files
and unrelated document attachments are not automatically selected.

Email is queued only after the user presses Send. Submission is bound to the
document for which the composer was opened. A supplier-link failure after
successful queueing does not invite a duplicate send.

Headers load in pages of 20; message bodies are fetched in batches of at most
20, and read updates in batches of at most 100. Permission and conversation
scope checks precede each message batch. Automatic refresh runs while the
conversation is visible and the document is clean; active dialogs, text
selection and deeper pagination pause replacement of the displayed content.
Stale pagination responses are discarded, and supplier unread badges change
after read confirmation succeeds.

## Local verification

- `python -m unittest discover -s tests -v`: **198 passing tests** at release
  preparation, including the final sender-account identity and layout-diagnostic
  regressions (the approved preview baseline had 190).
- `node --test tests/js/test_conversation_mount.js`: **21 passing tests**.
- Four production JavaScript modules pass `node --check`.
- `git diff --check`: passes.
- Separate actual-DOM composer/reminder harness: **5 passing checks**, all
  Frappe requests mocked and no real email queued.
- Design preview harness: **20 states across 11 DocTypes**, using the actual
  application JavaScript/CSS with synthetic records and mocked Frappe APIs.
  Zero JavaScript errors, zero unmocked RPC warnings, one panel per form.

The layout tests include the field-order algorithm and document metadata from
Frappe 16.62.0 / ERPNext 16.61.0. They are regression tests, not a live-site
migration or complete ERPNext browser test. The previews reproduce application
markup inside a representative document shell; they are not production screenshots.
The review PDF and interactive HTML clearly identify sample data.

## Changed code areas

| Area | Files |
| --- | --- |
| Tab repair and migration integration | `conversation_layout.py`, `conversation_schema.py`, `install.py` |
| Presentation, replies, batch loading, unmatched review | `conversation_policy.py`, `unified_conversations.py` |
| Frontend assets | `public/js/conversation_ui.js`, `public/js/conversation_composer.js`, `public/js/conversation_reminders.js`, `public/js/unified_conversations.js`, `public/css/conversations.css`, `hooks.py` |
| Regression coverage | `tests/test_conversation_layout.py`, `tests/test_conversation_review_api.py`, `tests/js/test_conversation_mount.js`, `tests/schema_snapshot.py`, layout fixtures |

## Approval and deployment verification

The user reviewed the preview and approved implementation across the supported
conversation documents. Deploy the approved source, build assets and run site
migration to repair the installed field layout. Verify the real RFQ Details, supplier panel, Opportunity Details,
customer panel and composers with the site's permissions and email accounts.
Review remaining legacy scripts against the installed app before disabling any
script that may still contain unrelated business logic. The design approval and
repository tests do not establish that the target site has completed deployment
or real browser validation. See the release notes and deployment guide.
