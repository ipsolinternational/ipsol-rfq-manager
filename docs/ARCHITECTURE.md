# Implementation architecture

## Main integration points

`ipsol_comms/hooks.py` uses Frappe v16's `extend_doctype_class` for Request for Quotation, rather than editing ERPNext source. The class mixin intercepts `send_to_supplier` and never calls the native portal/Website User creation path. The standard supplier email resend endpoint is also routed to the app sender.

The main ERPNext documents are unchanged:

- Opportunity (customer inquiry and items)
- Request for Quotation / Request for Quotation Supplier (supplier invitation and items)
- Supplier (master; primary group remains standard)
- Communication (native mailbox email and threading)
- Supplier Quotation / Supplier Quotation Item (commercial offers)
- ToDo (manager assignments)

App-owned data:

1. IPSOL Comms Settings — admin-only sending and reminder configuration
2. IPSOL Supplier Group Row — additional supplier classification (child rows)
3. IPSOL Conversation Link — explicit message-to-Opportunity/RFQ association, supplier identity, state and Needs Reply
4. IPSOL Email Seen — per-employee read tracking
5. IPSOL Email Delivery — idempotent outbound message, quotas, SMTP queue and reminder states

## Event flow

Incoming Email Account -> native Communication -> on_update event -> short background matcher -> company validation, reference/thread/sender checks -> IPSOL Conversation Link -> counters -> Opportunity/RFQ conversation API.

Outgoing RFQ: Submit -> ERPNext RFQ on_submit -> app mixin.send_to_supplier -> one Delivery per selected Supplier -> app dispatcher -> native Communication.email.make -> Email Queue -> reconciliation updates Sent status. No native update_supplier_contact/create_user.

Reminder scheduler checks each initial Sent Delivery 3/7 days after SMTP sending. A matched received supplier message immediately excludes that supplier. If a sender-address candidate exists but matching was uncertain, reminder sending is withheld for safety.

## Scaling and correctness

- One combined supplier tiles endpoint returns headers/summary only; opened tiles then fetch just their messages.
- Full rich HTML loads for one Communication at a time, is server-sanitized, and is displayed inside a sandboxed srcdoc iframe with scripts blocked.
- Sender addresses must belong to outgoing Email Accounts mapped to the RFQ/Opportunity company.
- Duplicate send prevention is a unique application-level delivery ID keyed by RFQ, Supplier and stage.
- Email quotas use a database row lock to serialize reservation across concurrent background workers; status checked again after acquiring the lock.
- App defaults to sending OFF and does not introduce irreversible custom migrations.

## Known staging verification requirements

The Frappe Framework/ERPNext runtime is not available in the file-building environment, so none of the following can be claimed as passed yet: app installation, DocType sync, migration, connection to Frappe Cloud, mailbox authentication, actual SMTP queue/IMAP behavior, Frappe form rendering, user permissions, native assignment and portal suppressions in a live bench. Run `STAGING_TEST_PLAN.md` before enabling dispatch.
