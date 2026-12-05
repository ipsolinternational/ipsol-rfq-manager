# Validation record

## 0.3.4 — original email design and pictures

Recorded 5 December 2026 for the shared sent/received email renderer.

| Check | Observed result |
| --- | --- |
| Offline Python suite | **208 tests passed** |
| Conversation controller tests | **24 tests passed**, including preserved HTML routing on all 11 documents |
| Renderer tests using actual DOM/CSS parsing | **23 tests passed** |
| Actual app JS with rich synthetic email fixtures | All **11 DocTypes** passed; no JavaScript errors or unmocked API warnings |
| Python compilation and all app JavaScript syntax | Passed |
| `git diff --check` | Passed |
| Ruff and isolated MariaDB migration/permission checks | Run by the release's GitHub Actions workflow; inspect its result |
| Real ERPNext browser, sandbox/CSP enforcement and email delivery | Not executed in this offline environment |

The renderer tests exercise embedded styles/classes, font/color/table design,
body backgrounds, linked private images with `fid`, raster data pictures,
external-image controls across HTML and CSS, safe link handling and full/latest
thread styling. They inspect the generated sandbox/CSP and active-content
filtering. A mocked resource interceptor verifies that parsing raw HTML does not
activate its image/frame/style requests. Tests cover iframe replacement/disposal
and selection detection so automatic refresh does not interrupt selected text.

The backend tests verify stored presentation is preserved only in the checked
display response, with existing composer/history sanitization unchanged and
internal notes excluded from an extracted customer inquiry. There is no filename
guessing for unresolved MIME CIDs. Upstream-sanitized or missing source material
cannot be recreated.

The local environment has jsdom and a static document renderer, but no usable
Chromium executable. Synthetic visual previews show the actual generated email
HTML rendered as an isolated document; they are not live ERPNext screenshots or
proof of browser security enforcement. Deployment acceptance remains necessary.

## 0.3.3 — approved conversation design across 11 documents

Recorded 5 December 2026 after the user approved the 20-screen design review.

| Check | Observed result |
| --- | --- |
| Offline Python suite | **198 tests passed** |
| Conversation mounting, actions, pagination and reminder interface suite | **21 tests passed** |
| Actual-DOM composer/reminder harness with all API calls mocked | **5 checks passed** |
| Design preview harness using actual app JS/CSS | **20 states across all 11 DocTypes**, no JavaScript errors/unmocked requests, one panel per form |
| Syntax checks | All **18** app JavaScript files passed; changed Python modules compile |
| `git diff --check` | Passed |
| Ruff and isolated MariaDB migration/permission checks | Run by the release commit's GitHub Actions workflow; inspect its result |
| Full ERPNext migration, real browser and outbound delivery | Not run in the offline environment; verify after site update |

The new tests cover the pinned Frappe field-order behaviour, all 11 dedicated
layouts, customized order repair, legacy field preservation, message/read
batch permissions, extracted-inquiry reply identity, unmatched/ambiguous email
scope, sender Account identity, stale pagination results, unread badge updates
and partial reminder failures. Deployment diagnostics now reject missing,
misplaced or duplicated tab/section/HTML controls instead of accepting an old
two-control layout.

The preview uses synthetic records inside a representative ERPNext shell. Native
tab labels/order were read from ERPNext 16.61.0 JSON metadata. Visual approval is
not evidence of a live-site migration or complete ERPNext integration test.
The approved HTML/PDF review pack remains a record of the design; it is not a
deployable replacement for the application assets and migration.

The release also restricts signatures to the exact Email Account records
assigned to the current user, preventing a different account with the same
address from supplying its signature. The company and standard email permission
checks remain in effect.

## 0.3.2 — operational permission-query repair

Recorded 4 December 2026 before publishing the repair.

- **147 offline Python tests passed**, including 14 new tests that exercise the actual shared Company helper and all three operational permission hooks.
- The new tests also execute the standard SQL predicates against SQLite for allow/deny assertions. They are not described as a live Frappe permission test.
- Running the new tests against the previous helper reproduces six failures, including the Administrator cases for shipments, activities and intercompany records.
- **Seven MariaDB permission-query tests** are supplied in the existing isolated database CI job. They reproduce error 1064 from the old empty predicate and verify the repaired SQL and restricted-user result sets. Inspect the commit's GitHub Actions result for execution status.
- Python compilation and whitespace checks passed locally. CI also runs Ruff, all existing migration checks and the conversation-interface tests.

The only operational behavior change is that the Administrator's unrestricted Company predicate is represented as valid SQL `1=1`. Named-user Company filtering, linked-document restrictions and intercompany role checks remain in effect. Confirm the Control Center on the deployed site after updating to **0.3.2**.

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
