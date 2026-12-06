# IPSOL / NIKEON ERP Development

This repository is a clean starting point for a new, step-by-step ERPNext customization project.

**Status:** No application package is present. The former IPSOL RFQ Manager source code, install hooks, scripts, tests, schema files, deployment configuration, and rollback tools were removed from the current `main` branch at the owner's request.

## Development rules

1. Start with standard ERPNext and Frappe v16, using a separate development/staging site.
2. Agree on requirements and preview the full screen before implementation.
3. Implement one independently testable workflow at a time.
4. Store every new change in source control with tests, permissions, and rollback instructions.
5. Do not touch production or restore the old RFQ Manager without explicit approval.
6. Use official ERPNext DocTypes and APIs wherever possible; avoid overwriting core DocTypes.

The previous project remains accessible in Git history for reference; it is **not installed** by this repository.

No app is installable from the current `main` branch.
