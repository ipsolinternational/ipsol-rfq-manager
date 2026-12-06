# Deployment (requires site administrator)

## Before installation

- Confirm exact Frappe and ERPNext v16 patch versions.
- Snapshot and back up the staging site, database and files.
- Confirm older `ipsol_rfq_manager` is uninstalled and custom Server/Client Scripts from the old app are disabled or removed; never remove unrelated FBR fields.
- Review the baseline `docs/FIELD_MAPPING.md`.

## Install into a v16 bench

Copy the repository content directory with `pyproject.toml` into `<bench>/apps/ipsol_comms`; then use:

```sh
bench pip install -e apps/ipsol_comms
bench --site <staging-site> install-app ipsol_comms
bench --site <staging-site> migrate
bench build --app ipsol_comms
bench --site <staging-site> clear-cache
```

## Configure

1. In **Email Account**, verify `company` is set correctly on all IPSOL/NIKEON CRM and outgoing procurement accounts.
2. In **Opportunity**, verify the CRM Email Account's Incoming settings and `Append To = Opportunity` and the existing company/team Assignment Rule for round-robin.
3. In **Request for Quotation**, select `RFQ Outgoing Email Account` before submitting an RFQ for sending. It must belong to that RFQ's company.
4. Open **IPSOL Comms Settings** as System Manager; inspect 120 / 180 limits, reminders day 3 and day 7, and confirm `dispatch_enabled=0` until tests pass.
5. Ensure scheduler and short/long queue workers are healthy.
6. Complete `docs/STAGING_TEST_PLAN.md`, especially the portal-user/welcome-email suppression test.

## After staging approval only

- Back up production, schedule a maintenance window, install on production and review Custom Field metadata.
- Repeat test with internal test suppliers. Confirm zero Website Users and zero welcome emails.
- Enable sending in IPSOL Comms Settings. Do not enable outgoing email if the company mapping is uncertain.
- Monitor Email Queue, Error Log, IPSOL Email Delivery and Communication inbox sync for at least the initial bulk send.
- To halt further app sends, System Manager unchecks **Enable Controlled Sending**. Native unrelated ERPNext mail is not affected.

## Rollback guidance

Disable app dispatch immediately, then stop scheduler jobs for this app as needed. Restore a staging-tested DB/site backup if structural rollback is required. Do not delete Custom Fields or app-owned records manually from production. Old Git commits and source code remain separate from this application.

**Important:** Frappe Cloud deployment cannot be performed in this file-generation environment. A supported Git repository and authorized Frappe Cloud bench controls are required; installing is an independent, explicit administrator action.
