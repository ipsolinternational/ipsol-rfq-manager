# IPSOL Comms v0.2.0 — Staging release notes

## Requested changes

1. Auto-link Opportunity emails by Customer RFQ reference and RFQ emails by RFQ number (subject/body), native links and In-Reply-To / Message-ID chains. Historical backfill is queued on document open; attachments and sanitized original HTML remain available.
2. Separate customer messages and internal company forwards; indicate forwarded original customer inquiries.
3. Manual Link, Unlink and Restore in both conversations. An explicit exclusion is persistent and is not overridden by background matching. Email is never deleted.
4. Supplier tiles render all suppliers in a scrollable view; search by supplier/email, filter by response status, newest incoming reply first.
5. Tile header shows Supplier Quotation number/link, response status in top-right and personal unread count in bottom-right.
6. Manual Send Reminder Now for one supplier or all zero-reply suppliers. The same two reminder stages and quota-controlled background queue apply. Automatic reminders remain Day 3 and Day 7 after confirmed initial send. No supplier with one or more real incoming replies is eligible.
7. RFQ sender defaults: IPSOL proc@ipsol-intl.com, NIKEON proc@ngt-fzco.ae. Valid outgoing Email Accounts mapped to their respective companies are required. No shared or fallback sender.
8. Supplier: one primary and 10 additional product groups; RFQ fetch up to 11 groups and 10 countries, including Poland + Italy simultaneously. Duplicates and blocked suppliers excluded.
9. List counters update on linked/unlinked/read events and show standard ERPNext statuses unchanged.

## Post-update Frappe Cloud checks

- Bench Group: deploy current `feature/ipsol-comms-v0.1` commit, then apply Site update/migrate/build, clear cache, and refresh the browser.
- Confirm both procurement Email Accounts are outgoing-enabled and mapped correctly in Email Account.Company.
- Open an Opportunity with existing customer RFQ number: watch automatic matching/backfill. Confirm internal forwards and customer messages are in the expected sections without manual link.
- Open a submitted RFQ with messages in email subjects and bodies: check supplier tile counts, newest-first, original HTML and attachments. For unresolved identities inspect Review/Possible Replies; auto-link must not mix suppliers or companies.
- Unlink a test message and refresh/backfill; it must stay unlinked. Restore and confirm it reappears.
- Test 500 suppliers scroll/search; test 11 groups and Poland + Italy filter; no duplicates.
- Confirm standard Opportunity Open/Quotation/etc and RFQ Draft/Submitted/Cancelled list statuses remain unchanged; email counters update after new messages and read/unlink actions.
- Test manual reminder when initial email is Sent and zero replies; once replied, it must skip. Maximum two reminders. With dispatch disabled, queued reminder must remain Pending.
- Confirm both company RFQ sender defaults; any cross-company sender must be rejected.
- Ensure an RFQ submit creates no Website Users, welcome emails or supplier portal accounts. Test native resend action and SMTP error paths.
- Verify FBR customizations still work, standard ERPNext tabs remain intact, and Frappe/ERPNext API compatibility on your exact patch versions.

## Known operational limitations

- Auto matching cannot safely assign ambiguous sender identities by RFQ number alone; those remain for manual review. Email sync from external mailboxes must first import the Communications.
- Header preload is bounded for performance; it is not safe to fetch 500 full HTML email bodies simultaneously.
- Quota controls are enforced for this app's outgoing requests; unrelated ERPNext-native mail is not within the app's total-domain quota.
- Installation and SMTP/IMAP workflows require staging validation. Do not merge/deploy to production or enable `IPSOL Comms Settings.dispatch_enabled` until passing that acceptance plan.
