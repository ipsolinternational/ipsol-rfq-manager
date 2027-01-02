from ipsol_comms.services.policy import ensure_signed, looks_signed

SIG = ('<table><tr><td><p>Best Regards,</p><p><b>Ahmad Ali Khan</b></p>'
       '<p>Manager – Global Supply Chain Operations</p><p>NIKEON GENERAL TRADING – FZCO</p></td></tr></table>')


def test_unsigned_rfq_gets_signature():
    body = "<p>Dear Sir/Madam,</p><p>Kindly send your offer urgently.</p>"
    out = ensure_signed(body, SIG)
    assert "Ahmad Ali Khan" in out and out.index("urgently") < out.index("Ahmad Ali Khan")


def test_template_with_own_signature_not_doubled():
    body = ("<p>Dear Sir,</p><p>Please quote.</p><p>Best Regards,</p><p><strong>Ahmad Ali Khan</strong></p>"
            "<p>Manager – Global Supply Chain Operations</p>")
    assert looks_signed(body, SIG)
    assert ensure_signed(body, SIG).count("Ahmad Ali Khan") == 1


def test_procurement_team_closing_replaced():
    body = "<p>Dear Supplier,</p><p>This is a reminder.</p><p>Best regards,<br>Procurement Team</p>"
    out = ensure_signed(body, SIG)
    assert "Procurement Team" not in out and "Ahmad Ali Khan" in out


def test_signature_goes_above_quoted_thread():
    body = ('<p>Reminder.</p><div class="ipsol-quoted-thread"><p>Best Regards, Someone Else</p></div>')
    out = ensure_signed(body, SIG)
    assert out.index("Ahmad Ali Khan") < out.index("ipsol-quoted-thread")


def test_no_signature_saved_leaves_body():
    assert ensure_signed("<p>x</p>", "") == "<p>x</p>"


def test_one_rfq_per_supplier_per_case():
    from ipsol_comms.services.policy import suppliers_already_on_case
    rows = [("RFQ-1", "Womic"), ("RFQ-1", "Permanent"), ("RFQ-2", "Womic")]
    assert suppliers_already_on_case(["Womic", "NewCo"], rows) == {"Womic": "RFQ-1"}
    assert suppliers_already_on_case(["NewCo"], rows) == {}


def test_case_item_codes():
    from ipsol_comms.services.case_status import case_item_codes
    codes = ["VLV-0156-01", "VLV-0156-28", "NGT-0137-271", "10100009901", "GV-01560-2"]
    assert case_item_codes(codes, "2026-00156") == ["VLV-0156-01", "VLV-0156-28"]
    assert case_item_codes(codes, "2026-00137") == ["NGT-0137-271"]
    assert case_item_codes(codes, None) == []


def test_salutation_uses_last_name_or_sir_madam():
    from ipsol_comms.services.policy import salutation_name
    assert salutation_name("Michelle", "Wang") == "Wang"
    assert salutation_name("Michelle", "") == "Michelle"
    assert salutation_name("Sales", "Team") == "Sir/Ma'am"
    assert salutation_name("", "") == "Sir/Ma'am"
    assert salutation_name("info@x.com", None) == "Sir/Ma'am"


def test_stage_confirmed_from_emails_is_a_floor():
    from ipsol_comms.services.case_status import decide
    assert decide({"manual_floor": 7})[1] == "Offer Submitted"
    assert decide({"manual_floor": 12})[1] == "Delivered"
    assert decide({"manual_floor": 7, "so_submitted": True})[1] == "PO Received (Won)"
