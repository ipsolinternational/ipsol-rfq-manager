# 0.3.4 — Original email formatting and pictures

The approved conversation layout is retained. This release improves the contents
of sent and received email cards across all 11 customer/supplier documents.

## Display improvements

- Preserve available email style sheets, classes, fonts, colors, backgrounds,
  table widths/cell spacing/borders, alignment and branded signatures.
- Display attached inline pictures and raster data images automatically. Preserve
  Frappe's private File URLs, including their `fid` parameter.
- Show external pictures by default, with the existing per-message hide/show
  control. That control also applies to external CSS and HTML background images.
- Keep the original styles when switching between the latest message and full
  quoted thread. Long/wide emails remain scrollable inside their message card.
- Keep email styles inside the message viewer so they cannot rename, recolor or
  rearrange the surrounding ERPNext form. **Details** and all conversation tabs
  keep the 0.3.3 layout, labels and actions.
- Stop automatic conversation replacement while the user selects text inside
  an email. Release iframe listeners/observers when refreshing or navigating.

The documents are Lead, Opportunity, Quotation, Sales Order, Delivery Note,
Sales Invoice, Request for Quotation, Supplier Quotation, Purchase Order,
Purchase Receipt and Purchase Invoice.

## Rendering boundary

Permission-checked body endpoints add `display_html` / `display_format` for the
isolated viewer. These values contain **untrusted stored email content** and must
never be inserted into Desk's DOM or sent as outgoing messages. Existing
`content`, composer/history and signature sanitization remain separate.

The shared renderer parses email HTML in an inert template. It copies supported
presentation into an iframe with a no-script sandbox and restrictive CSP. Scripts,
event handlers, forms, nested frames, active embeds, external style sheets and
remote fonts are removed or blocked. Approved image URLs are collected into the
generated image policy. Raw SVG/data documents and unresolved MIME CIDs are not
treated as raster pictures. Links open separately without an opener/referrer.

Same-origin measurement is permitted for frame sizing and authenticated File
images; the frame never allows scripts. CSS only affects the email document.
The DOM tests inspect these boundaries; an actual browser/ERPNext acceptance test
is still required after deployment.

## Available-source limits

The display preserves what is saved in `Communication.content`. Pinned Frappe
16.62.0 sanitizes inbound content and rewrites MIME CIDs to File URLs before
storage. A design or picture removed upstream cannot be reconstructed by the
viewer. Remaining unresolved CIDs receive a readable placeholder; filenames are
not guessed. Unavailable/deleted files and remote hosts can still prevent a
picture from loading. Outlook-only VML, scripts and remote web fonts are not
recreated. Ordinary local fonts use the user's installed font/fallback.

Extracted customer inquiries retain the conservative external-only content;
internal introductory notes are never added to that view. The complete stored
forwarded email remains in its original internal conversation card.

## Deployment

Deploy `main` containing **0.3.4**, complete the normal site update/migration,
rebuild assets, clear the site cache and hard-refresh ERPNext. Keep
`ipsol_customer_conversation_app = 1`; there is no new activation key or paid API.
Existing RFQ dispatch limits, Email Account polling, outgoing account assignment
and duplicate Client Script cutover remain as documented in
[DEPLOYMENT.md](DEPLOYMENT.md).

Verify a received supplier offer, a sent customer quotation, its signature/table
and inline image, the external-image toggle, full/latest thread and standard
Details tab. No production site deployment, actual email delivery or business
document submission is performed by the source validation.

See [VALIDATION.md](VALIDATION.md) and the release's GitHub Actions run for results.
