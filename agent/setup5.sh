#!/bin/bash
# Phase 2 of the server workflow: supplier waves, costing with freight, offers, orders, payments, logistics.
# Run as claudebot:  bash /home/claudebot/ipsol-agent/setup5.sh   (safe to run twice)
set -e
cd ~/ipsol-agent
mkdir -p tmp logs state

python3 - <<'PY'
p = "precheck.py"; s = open(p).read()
if 'job == "offers"' not in s:
    s = s.replace('json.dump(work, open(f"tmp/{job}.json", "w"), indent=1)', '''if job == "rfq":
    # supplier top-up waves requested by ERPNext (fewer than 4 quotes before the due date)
    tops = api("/api/resource/Comment", filters=[["reference_doctype", "=", "Opportunity"], ["content", "like", "CLAUDE-TOPUP-NEEDED%"],
               ["creation", ">", since]], fields=["reference_name", "content"], limit_page_length=50).get("data", [])
    work += [{"topup_case": c["reference_name"], "note": c["content"]} for c in tops]
if job == "offers":
    q = api("/api/resource/Quotation", filters=[["docstatus", "=", 1], ["modified", ">", since]],
            fields=["name", "party_name", "customer_name", "opportunity", "company"], limit_page_length=40).get("data", [])
    done = {c["reference_name"] for c in api("/api/resource/Comment", filters=[["reference_doctype", "=", "Quotation"],
            ["content", "like", "CLAUDE-OFFER-DRAFTED%"]], fields=["reference_name"], limit_page_length=500).get("data", [])}
    work = [x for x in q if x["name"] not in done]
if job == "orders":
    po_in = api("/api/resource/Comment", filters=[["content", "like", "CLAUDE-PO-RECEIVED%"], ["creation", ">", since]],
                fields=["reference_doctype", "reference_name", "content"], limit_page_length=40).get("data", [])
    so = api("/api/resource/Sales Order", filters=[["docstatus", "=", 1], ["modified", ">", since]],
             fields=["name", "customer_name", "company", "payment_terms_template"], limit_page_length=40).get("data", [])
    po = api("/api/resource/Purchase Order", filters=[["docstatus", "=", 1], ["modified", ">", since]],
             fields=["name", "supplier_name", "company", "status"], limit_page_length=40).get("data", [])
    sup = api("/api/resource/Communication", filters=[["reference_doctype", "=", "Purchase Order"], ["sent_or_received", "=", "Received"],
              ["communication_medium", "=", "Email"], ["creation", ">", since]],
              fields=["name", "reference_name", "sender", "subject"], limit_page_length=40).get("data", [])
    work = ([{"customer_po": x} for x in po_in] + [{"sales_order": x} for x in so] + [{"purchase_order": x} for x in po]
            + [{"supplier_email": x} for x in sup if x["name"] not in handled])
json.dump(work, open(f"tmp/{job}.json", "w"), indent=1)''', 1)
    open(p, "w").write(s)
PY

# --- rfq: supplier waves
grep -q "TOP-UP WAVES" prompts/rfq.md || cat >> prompts/rfq.md <<'EOF'

TOP-UP WAVES: entries {"topup_case": case} mean the case has fewer than 4 supplier quotations close to the due date.
For each: list the suppliers already invited on the case's RFQs; find NEW suppliers for the same items (ERPNext suppliers of the group not yet invited, then python3 ~/ipsol-agent/finder/find_suppliers.py "<group or keyword>" <origin> 40, adding new ones as Supplier + Contact with no duplicates). Create a second RFQ for the case with only the new suppliers, schedule_date = due date minus 1 day (at least 2 days from today), and a message asking for an urgent offer. Same CHECK_MODE rule as above. Also send a polite reminder (ipsol_comms.services.dispatch.send_conversation on the old RFQ) to invited suppliers still 'Awaiting Reply' or 'Will Quote' - in CHECK_MODE=1 only list them in the Agent Question instead.
Then comment on the Opportunity 'CLAUDE-TOPUP-DONE <rfq> <n> new suppliers'.
EOF

sed -i "s/Never create, submit or send a customer Quotation./Never submit or send a customer Quotation (drafts only)./" prompts/eval.md
# --- eval: freight, lumpsum, draft quotation in the customer's format
grep -q "FREIGHT AND OFFER" prompts/eval.md || cat >> prompts/eval.md <<'EOF'

FREIGHT AND OFFER (replaces the last step above):
- Our offer basis: EXW unless the customer asked for CFR/CIF/FOB/DAP (read the customer's RFQ and the case comments). For CFR/CIF: get the forwarder rate from the case conversation (forwarder emails) if present; if not, create an Agent Question kind Question 'Freight rate needed - <case>' with weight/volume/origin port and the destination, and use your best estimate meanwhile, clearly marked. Put the freight in the Costing Sheet freight_cost and add USD 500 lumpsum (documents, handling, bank) in documentation_cost. For FOB: add only the origin charges plus USD 500 lumpsum.
- Margin 20 % (default_margin_percent 20) unless an Agent Question rule or an 'AHMAD:' comment says otherwise.
- Option 1 and option 2: one Costing Sheet each (ipsol_comms.services.costing.make_costing_sheet {opportunity, new_revision:1} for the second).
- Create the DRAFT Quotation from each costing: ipsol_comms.services.costing.make_quotation {costing_sheet}. Never submit it.
- Agent Question kind Approval 'Approve quotation <quotation> - <case>' with: due date, offers received, chosen suppliers, cost, margin, selling total, basis, lead time, validity, and the customer's offer format (Customer field Offer Format: 'Priced + Unpriced' for FFC = two PDFs; otherwise one priced PDF). Ahmad approves by submitting the Quotation in ERPNext.
EOF

# --- customer: mark customer POs for the orders job
grep -q "CLAUDE-PO-RECEIVED" prompts/customer.md || cat >> prompts/customer.md <<'EOF'

If the customer's email contains a Purchase Order / LOI / work order (attachment or text), do not reply: add a Comment on the case (Opportunity) 'CLAUDE-PO-RECEIVED <communication>' and leave it to the orders job.
EOF

# --- offers: send approved quotations to the customer (after Ahmad's yes)
cat > prompts/offers.md <<'EOF'
TASK: approved (submitted) quotations -> offer email for Ahmad's approval. Never send without an Answered 'send'.
Work list: tmp/offers.json (submitted Quotations without the comment 'CLAUDE-OFFER-DRAFTED').
For each:
1. Check in the case conversation that the offer was not already emailed. If it was, comment 'CLAUDE-OFFER-DRAFTED already sent' and stop.
2. Files: POST /api/method/ipsol_comms.services.quotation.offer_files {quotation} -> list of File names (priced PDF, plus the unpriced PDF for 'Priced + Unpriced' customers).
3. Find the customer's inquiry email on the case (the Communication the customer sent us, latest in that thread) and the mailbox it came to.
4. Write the offer email: 'Dear Mr./Ms. <Name>,' then a short professional text: reference to their RFQ number and date in words, our quotation number, basis (EXW/CFR...), validity, lead time, payment terms, the attached file names, and an offer to clarify anything. No supplier names, no costs, no margins.
5. Agent Question kind Approval 'Send offer <quotation> - <customer>' with reference_doctype 'Communication', reference_name = the customer's email, suggested_answer = the email text, and in question: to, cc, sender mailbox, subject 'Re: <their subject>', attachments (File names as a JSON list). Ahmad replies 'send' (or edits the text).
6. Comment on the Quotation 'CLAUDE-OFFER-DRAFTED <agent question>'.
The answers job sends it with ipsol_comms.services.dispatch.send_conversation {doctype:'Quotation' or the case, name, sender, to, cc, subject, body_html, reply_to_communication, attachments: the File names JSON}.
End with one line per quotation.
EOF

# --- orders: customer PO -> SO -> supplier PO -> issuance -> OA, payments (Ammar), logistics
cat > prompts/orders.md <<'EOF'
TASK: order execution. CHECK_MODE does not matter here: every step that commits money or a document goes to an Agent Question first. Never submit Sales Orders, Purchase Orders, Payment Entries or Journal Entries; Ahmad (or Ammar for payments) submits.
Work list: tmp/orders.json with entries customer_po, sales_order, purchase_order, supplier_email.

customer_po (comment CLAUDE-PO-RECEIVED <communication> on a case):
- Read the PO (attachment and text). Compare with our submitted Quotation of the case: items, quantities, unit prices, currency, delivery basis, delivery time, payment terms, validity, special conditions (LD, bank guarantee, inspection, documents).
- If no Sales Order exists for the case: GET /api/method/erpnext.selling.doctype.quotation.quotation.make_sales_order?source_name=<quotation>, set po_no / po_date from the customer PO, delivery_date, and insert it as DRAFT (POST /api/resource/Sales Order).
- Agent Question kind Approval 'Customer PO <po_no> - <case>' listing every mismatch (or 'matches the quotation') and the draft Sales Order. Ahmad submits the SO.
- Draft (do not send) an acknowledgement to the customer in the same Agent Question's suggested_answer.

sales_order (submitted SO):
- If it has no Purchase Orders yet: POST /api/method/ipsol_comms.services.orders.make_purchase_orders {sales_order} (draft POs from the costing's suppliers). Fill custom_attention, custom_po_subject, custom_supplier_reference (their quotation no.), custom_mode_of_shipment, payment terms from the supplier's offer.
- Agent Question kind Approval 'Approve PO <po> - <supplier>' with supplier, amount, terms, delivery, and the margin check against the SO. Ahmad submits the PO.
- Advance from the customer due (payment terms with advance / LC): Agent Question kind Check assigned to ammar@ipsol-intl.com 'Customer advance / LC - <SO>' with amount, terms and the bank details to use.

purchase_order (submitted PO):
- Not yet issued (no Sent email on the PO): GET /api/method/ipsol_comms.services.po_conversations.issuance_email?po=<po> for the template text and PDF; Agent Question kind Approval 'Issue PO <po> to <supplier>' with suggested_answer = the email. The answers job sends it on 'send' from the company's proc mailbox in the supplier's RFQ thread.
- Supplier advance due (PO payment terms): Agent Question kind Check assigned to ammar@ipsol-intl.com 'Supplier advance - <po>' with amount, currency, due date, proforma invoice from the supplier (ask the supplier for it if missing, through an Approval).
- Issued more than 10 working days ago and no Order Acknowledgement from the supplier: Approval with a polite reminder asking for the OA, production schedule and ready date.

supplier_email (a supplier wrote on a Purchase Order):
- OA / schedule / ready date: comment 'CLAUDE-OA <date>' or 'CLAUDE-READY <date>' on the PO; reply thanks (as an Approval draft).
- Goods ready: Agent Question kind Approval 'Dispatch approval - <po>' for Ahmad (inspection needed? documents: commercial invoice, packing list, CoO, MTC, test certificates); and kind Check to ammar@ipsol-intl.com for the balance payment before dispatch if the terms say so. For CFR/CIF orders also ask the freight forwarder for booking (Approval draft).
- Shipping documents (B/L, AWB, invoice, packing list): attach-check them against the PO and the customer's LC/PO terms; list discrepancies in an Agent Question kind Check.
- Delay, quality claim, short shipment, wrong item: Agent Question kind Question for Ahmad with the facts and a suggested reply; never accept or reject a claim yourself.
After each supplier_email append its name to state/handled.txt.
End with one line per entry.
EOF

# --- answers: add offer and PO sending
grep -q "Send offer" prompts/answers.md || cat >> prompts/answers.md <<'EOF'
For 'Send offer ...' / 'Issue PO ...' / other Approvals with an email draft answered 'send' (or edited text): send it once with ipsol_comms.services.dispatch.send_conversation using the to/cc/sender/subject/attachments written in the question (reply_to_communication = the referenced Communication when there is one). Check first that it was not already sent. Put the Communication name in outcome.
EOF

# --- cron
( crontab -l 2>/dev/null | grep -v "run-job.sh offers" | grep -v "run-job.sh orders";
  echo "10,40 8-21 * * * ~/ipsol-agent/run-job.sh offers sonnet >> ~/ipsol-agent/logs/offers.log 2>&1";
  echo "15,45 9-20 * * 1-6 ~/ipsol-agent/run-job.sh orders sonnet >> ~/ipsol-agent/logs/orders.log 2>&1" ) | crontab -

set -a; . ./.erp.env; set +a
for j in rfq offers orders; do if python3 precheck.py $j; then echo "precheck $j: work found"; else echo "precheck $j: nothing to do"; fi; done
grep -c "TOP-UP WAVES" prompts/rfq.md; grep -c "FREIGHT AND OFFER" prompts/eval.md; ls -l prompts | wc -l; crontab -l | grep -c run-job
echo SETUP5 OK
