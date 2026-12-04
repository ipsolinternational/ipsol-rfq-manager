# 0.3.2 — Opportunity Control Center permission-query repair

## Reported failure

With app version 0.3.1 installed, loading Opportunity Control Center failed while fetching linked **IPSOL Shipment** records:

```text
MySQLdb.ProgrammingError: (1064, "You have an error in your SQL syntax ...")
WHERE ... AND (() and ((coalesce(sales_order,'')='' or ...)))
```

The shared `operations_common.company_query()` helper returned an empty string for the Administrator's unrestricted company scope. Each operational permission hook wrapped that string in parentheses. MariaDB rejects the resulting empty expression `()`.

## Fix and scope

The helper now returns the complete true predicate `1=1` for Administrator. This removes the syntax defect while keeping the other predicates intact. It repairs all three callers:

- **IPSOL Shipment** — including the Opportunity Control Center's linked shipments.
- **IPSOL Sales Activity** — including activities shown by Control Center and list/report queries.
- **IPSOL Intercompany Deal** — including its company and source-quotation predicates.

Named users still receive a permission-filtered Company list. An empty allowed-company list still returns `1=0`. Shipment source-order restrictions, activity source-document restrictions, and intercompany manager-role/both-company/quotation restrictions remain active. The repair does not remove or bypass permission hooks.

## Verification

New unit tests exercise the real shared helper together with each permission hook rather than replacing the helper with a constant mock. A dedicated MariaDB regression script executes the generated predicates against isolated test tables. It verifies SQL syntax and visible rows for Administrator, restricted named users, empty allowed scopes and escaped identifiers used as data.

The existing migration repair and conversation-interface tests also remain in the validation workflow. The GitHub Actions result for the deployed commit is the authoritative CI result. This is not a full ERPNext site/browser test.

## Deploy

1. Build/deploy the new `main` revision containing version **0.3.2** and complete the site update.
2. Confirm the installed app version is **0.3.2**, clear cache and reload ERPNext.
3. Open the same Opportunity and its Procurement Control Center.
4. Verify linked shipments, sales activities and intercompany records under the Administrator and an appropriately restricted named user.

No new site setting, Client Script, Server Script or database-column change is required for this repair. Existing conversation activation settings and the 0.3.1 read-flag migration repair remain in place.
