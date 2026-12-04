# Validation record

## 0.3.1 — migration and legacy conversation repair

Recorded 4 December 2026 before publishing the repair.

| Check | Observed result |
| --- | --- |
| Offline Python suite, including migration and deployment diagnostics | **133 tests passed** |
| Real shipped JavaScript controller against bounded form/DOM doubles | **10 tests passed** |
| Python compilation | Passed |
| JavaScript syntax, all 15 app scripts | Passed |
| `git diff --check` | Passed |
| MariaDB strict checkbox conversion | Four isolated database tests supplied in a dedicated GitHub Actions job; inspect that commit's CI result |
| Full ERPNext site migration/browser confirmation | Requires deployment on the target site; not run locally |

The local coding environment has no MariaDB service. The separate CI database job reproduces the original failing ALTER, invokes the actual repair module against MariaDB 11.4, and retries the same ALTER. It also checks retained read states, unchanged email bodies/timestamps, audit-before-write, idempotence and transaction rollback. This is not a full Frappe site migration. Ruff runs in the GitHub validation job.

The reported Frappe Cloud failure occurred before successful activation of the patch. After deploying the repair, confirm the site update status is **Success**, the installed app is **0.3.1**, and the conversation flag is enabled before verifying the interface.

## 0.3.0 — integrated workflow baseline

Recorded 4 December 2026 for the integrated patch before commit.

| Check | Observed result |
| --- | --- |
| `python -m unittest discover -s tests -q` | **116 tests passed** |
| Python compilation of app and supplied Bench suite | Passed |
| Ruff 0.17.6 `--select F` across app/tests | Passed |
| Node `--check` for all app JavaScript files | Passed |
| `git diff --check` | Passed |
| Fresh and repeated installer metadata contract | Passed in an isolated metadata model |
| Every registered app hook function and asset exists | Passed |
| Native source/UOM fields used by order mappings | Verified against pinned ERPNext 16.61.0 metadata |
| Real Frappe/ERPNext Bench workflow suite | **Not executed in this environment**; three tests included |
| Live browser, outbound account routing, PDF rendering, site permissions/workflows/taxes | **Not executed in this environment** |
| Simultaneous database transaction/concurrency acceptance | **Not executed in this environment**; locking policy covered by boundary tests |

The offline suite contains real calculation tests plus policy tests using controlled Frappe boundary doubles. It also tests schema/registration structure, request idempotence, supplier drafting/attachments and a 500-supplier batched conversation case. These results must not be represented as 116 live ERPNext transaction tests.

## Reference source

- [ERPNext v16.61.0](https://github.com/frappe/erpnext/tree/d770a3a62e21113b61c0c9fb932ad5ee236b74ef)
- [Frappe v16.62.0](https://github.com/frappe/frappe/tree/3a3434b95006c233d69641258436151c1b7a244c)

Pinned source inspection verified native RFQ/SQ/SO/PO mapping, workflow methods, permission-hook calling semantics, the email composer API and background/lifecycle helpers. The local coding runtime was Python 3.12.16 / Node 24.22.3; the pinned upstream applications require their normal Python 3.14 hosting environment.

No production site was accessed, no real email was sent, no customer quotation/order was submitted on a live site, and no accounting entry was posted during development.

Follow [DEPLOYMENT.md](DEPLOYMENT.md) to record staging results against the deployed commit.
