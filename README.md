# IPSOL RFQ Manager — staging candidate

Fresh ERPNext/Frappe v16 application. Do not install alongside another RFQ or Email Queue controller override. Restore core ERPNext files to the official release before testing.

## Deployment
Install on an isolated Frappe Cloud v16 staging site, migrate, and confirm the scheduler and hooks. Set site config ipsol_rfq_dispatch_enabled to 1 only after controlled-recipient testing. Defaults: site-wide 180 recipient attempts per rolling hour, RFQ 120, at least 30 seconds between RFQ reservations. Limits can be lowered with ipsol_domain_hourly_limit and ipsol_rfq_hourly_limit. A site-wide limit is not a provider-wide limit: other sites, external clients, and direct SMTP paths are not covered. Coordinate a provider-side quota.

## Operation
Tools > Get All Suppliers by Group adds permission-visible, active suppliers from the selected exact group, excluding duplicates. Repeat for additional groups. Missing emails are unchecked. Submit with a nonempty email-only template. Native PDF, attachments and Communication creation are retained. The scheduler prepares up to ten pending rows per minute. Native Email Queue handles delivery and retries. A queued row is not proof of delivery; email_sent is reconciled when a linked queue is Sent. Failed preparation requires administrator investigation; no automatic resend of uncertain preparation.

## Release gates
Test with controlled recipients, including 500 mocked suppliers, two simultaneous RFQs, quota rollover, retries, worker restart, cancellation, missing email, blocked supplier, permission boundaries, PDF supplier specificity, reply threading, no new users, scheduler disabled, and normal email. Confirm actual outgoing queue dispatch invokes the custom controller in the installed Frappe revision. Verify no alternative direct SMTP path. Native queue ordering and scheduler frequency may reduce throughput. Reservations are conservative and retained; establish retention policy before production. No production deployment or runtime tests have been performed.
