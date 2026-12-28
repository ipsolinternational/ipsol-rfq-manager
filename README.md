# IPSOL / NIKEON Communications — Frappe ERPNext v16 app

**Version:** 0.2.0 (staging candidate; NOT production-approved)

This is a newly authored Frappe app. It does **not** restore the retired RFQ Manager package. Its Python import name is `ipsol_comms`.

## v0.2 conversation and supplier workflow changes

- Automatically search already imported Communications by exact **Customer RFQ #** and **RFQ number** in subject and body, native document links, existing link fields and reply-thread Message-ID. A background backfill runs when the document opens and when the RFQ/Opportunity reference or supplier list changes. Company and supplier identity checks prevent cross-company/cross-supplier false links. Ambiguous matches stay in Review, rather than silently attaching the wrong email.
- Separate internal-only IPSOL/NIKEON messages from customer correspondence; label the initial staff-forwarded customer inquiry without pretending the staff sender is the customer. Show the latest formatted email as soon as the conversation tile is opened. Header prefetching is bounded so large RFQs remain responsive.
- **Link / Unlink / Restore Email** in Opportunity and RFQ. Unlinking keeps the original Communication and records a document-level exclusion that automatic backfill cannot override; users can explicitly restore it.
- Supplier tiles: **all** suppliers in a scrollable list (no Show More), supplier/email search and response-status filter, most recent received replies first, response status top right, Supplier Quotation numbers in the collapsed header and new/unread count at the bottom right.
- **Send Reminder Now** for one zero-reply supplier or all eligible suppliers. Manual and automatic reminders share the same two stages, 120/180 hourly limits, and zero-reply eligibility; the initial RFQ must have been sent, and an already replied supplier is never eligible. Automatic schedule remains Day 3 / Day 7.
- Required outgoing RFQ sender for **NIKEON**: `proc@ngt-fzco.ae`. Required outgoing RFQ sender for **IPSOL**: `proc@ipsol-intl.com`. Company-mapped, outgoing-enabled Email Accounts are required; the app never guesses a different account.
- Supplier master supports **one primary + up to ten additional Supplier Groups**. RFQ selector supports **up to 11 selected groups** and **up to 10 countries**, e.g. Pipe Fittings + Valves in Poland + Italy.
- Opportunity/RFQ list counters update on Communication matches and read/unlink events via debounced realtime refresh, with visible custom counter columns. Standard ERPNext status indicators remain untouched. The stored list unread count is a shared team counter; conversation panels also show individual-user unread counts.

**IMPORTANT:** v0.2 passed offline tests only. The application has not been verified in a running Frappe Cloud bench with customer/supplier Email Accounts. Do not enable controlled dispatch until the portal-account, reminder and quota tests on staging pass.

## Functional scope

- **Opportunity:** Existing Customer RFQ Number, Customer Conversation tab/HTML, customer/internal email matching, full sanitized HTML read, Reply/Reply All/Forward with rich-text editor, per-employee read state and team action status.
- **Request for Quotation:** Existing Supplier Conversation tab/HTML, supplier tiles, per-supplier received reply counts, replied-supplier counts, per-employee unread, new-reply-first sorting and manual linking/possible replies.
- **Supplier:** Primary Supplier Group (ERPNext), additional groups child table, verification, manufacturer/trader/stockist classification, blocked supplier and product capability notes; edit from an RFQ tile.
- **Supplier selection:** Multiple Supplier Groups (primary and additional), countries, classification and verification, deduplication, disallowed-address exclusion.
- **RFQ sending:** A Frappe v16 mixin overrides the native `send_to_supplier()` method and sends through a dedicated background queue. **It does not invoke native portal user/contact creation or welcome emails.** Each recipient gets one message, with the company-verified sender. No supplier portal login is required.
- **Hourly app limits:** 120 RFQ recipient attempts per sender domain; 180 total app-controlled recipient attempts per sender domain. This does not rate-limit unrelated native ERPNext mail.
- **Reminders:** Only zero-reply suppliers; Day 3 and Day 7 from observed SMTP-sent status; maximum two; never resend when a supplier reply is linked. Additional cautious sender-address check holds ambiguous cases.
- **Supplier Quotation:** Marking “Quotation Received” creates or reopens a draft mapped from standard RFQ items; offer attachments can be linked.
- **Dashboards:** Opportunity due today/overdue, RFQ CST due/overdue, native Frappe team assignment and CST status.
- **Performance:** Company-aware matching, persistent links, header-first pagination, load body only on expansion; the UI renders a maximum of 40 supplier tiles at a time.

## Install safely

**Do not install directly on IPSOL production.** Create a staging copy and run `docs/STAGING_TEST_PLAN.md` first. The default `IPSOL Comms Settings.dispatch_enabled` is OFF, so installation does not automatically send RFQs.

For a locally controlled Frappe/ERPNext v16 bench:

1. Extract this project folder into `<bench>/apps/ipsol_comms` (the folder containing `pyproject.toml`).
2. In the bench directory:

   ```bash
   bench pip install -e apps/ipsol_comms
   bench --site <STAGING-SITE> install-app ipsol_comms
   bench build --app ipsol_comms
   bench --site <STAGING-SITE> migrate
   bench --site <STAGING-SITE> clear-cache
   ```

3. Inspect `IPSOL Comms Settings` (sending disabled), supplier groups, Email Account mappings and company permissions.
4. Perform real-mailbox staging tests with internal dummy suppliers and customer emails.
5. A System Manager can enable controlled dispatch **after acceptance tests pass**.

**Frappe Cloud:** Its App Management feature requires a suitable Git repository/branch and bench installation access. The source in this ZIP must first be committed to a Git repository accessible to Frappe Cloud. This package alone is not proof of deployment.

## Existing fields protected

`ipsol_comms/setup.py` reads the current ERPNext metadata for every required field. Existing fields of compatible types are **reused without mutation**. Missing fields are created. Incompatible type conflicts fail closed without overwriting or deleting fields. In particular, FBR fields on Company/Sales Invoice are not touched.

The owner-provided file `Avaialbe customr feilds in erp next.csv` was used as the baseline; see `docs/FIELD_MAPPING.md`.

## Operational warnings

- HTML is sanitized and displayed in sandboxed iframes; exact Outlook pixel-perfect replication is not guaranteed for blocked scripts or remote images. Remote images are off by default.
- “Sent” means accepted by the sending SMTP server as recorded by the Email Queue, **not proven mailbox delivery**.
- The app controls outgoing emails it initiates, not all unrelated ERPNext mail. IMAP import depends on your Email Account/hosting schedule.
- Foreign-company matches are rejected. Ambiguous messages are review-only.
- **Staging validation has not yet occurred.** Offline syntax/unit checks are not a substitute for a Frappe Cloud bench and live IMAP/SMTP tests.

## Tests

```bash
python -m compileall -q ipsol_comms
for f in ipsol_comms/public/js/*.js; do node --check "$f"; done
PYTHONPATH=. pytest -q
```

## Documentation

- `docs/FIELD_MAPPING.md` — existing and newly required Custom Fields
- `docs/STAGING_TEST_PLAN.md` — detailed integration acceptance
- `docs/DEPLOYMENT.md` — deployment checklist and controls
- `docs/ARCHITECTURE.md` — code modules and safety design

Copyright IPSOL International.
