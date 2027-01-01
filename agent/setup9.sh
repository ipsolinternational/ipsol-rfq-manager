#!/bin/bash
# 1-Jan-2027 (Ahmad): a brand / make named by the customer settles the origin.
# Run as claudebot:  bash ~/ipsol-agent/setup9.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
grep -q "BRAND = ORIGIN CLEAR" CLAUDE.md || cat >> CLAUDE.md <<'EOF'

## BRAND = ORIGIN CLEAR (Ahmad, 1-Jan-2027; overrides the origin rules where a brand is named)
- If the customer's email, attachments or item specs name a brand / make / manufacturer / model (e.g. "Make: Fisher", "Rotork or equivalent", "Sandvik tubes", "Klinger", a part number of a named OEM), the origin is CLEAR for those items: add Comment 'CLAUDE-ORIGIN: brand <Brand> (<where found>)'. No origin question to Ahmad or to the customer.
- Suppliers for those items: the brand's manufacturer (OEM) and its authorised distributors / stockists of that brand, in any country except Pakistan, India, Israel and Iran. Check the OEM's own website (distributor or contact page) for the official partners. "<Brand> or equivalent" also allows other reputable makers of the same product; state that in the RFQ approval question.
- Items in one case without a brand still follow the origin rule (ask, unless the customer stated the countries). Items with a brand are not held back by them: the RFQ for the branded items can go first.
- ACKNOWLEDGEMENT when the origin is clear (brand named, or countries stated by the customer): send it AUTOMATICALLY, whatever CHECK_MODE is, with ipsol_comms.services.dispatch.send_conversation (NIKEON mailbox, in the customer's thread, the standard text, no origin question; include the missing-spec line only if specs are really missing). Check first that no acknowledgement was already sent on the case. Then comment 'CLAUDE-ACK sent <communication>' and tell Ahmad in one Agent Question kind Check 'Acknowledged <case> - brand <Brand>' (no approval needed).
- Origin NOT clear: as before (acknowledgement for Ahmad's approval, asking the origin; no RFQ until confirmed).
EOF
grep -q "BRAND GATE" prompts/rfq.md || cat >> prompts/rfq.md <<'EOF'

BRAND GATE: a comment 'CLAUDE-ORIGIN: brand <Brand> ...' passes the ORIGIN GATE. Invite the OEM and its authorised distributors of that brand (see CLAUDE.md BRAND = ORIGIN CLEAR); one email per company; still foreign only and never Indian, Israeli or Iranian.
EOF
echo "brand rule: $(grep -c 'BRAND = ORIGIN CLEAR' CLAUDE.md)  brand gate: $(grep -c 'BRAND GATE' prompts/rfq.md)"
echo SETUP9 OK
