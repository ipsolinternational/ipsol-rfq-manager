from ipsol_comms.services.costing_calc import due_state, lowest_offer, tech_group


def test_lowest_offer_skips_rejected_and_unpriced():
    cells = {"SQ-1": {"rate_q": 5.0}, "SQ-2": {"rate_q": 3.0}, "SQ-3": {"rate_q": 0}}
    assert lowest_offer(cells, {"SQ-1", "SQ-2", "SQ-3"}) == "SQ-2"
    assert lowest_offer(cells, {"SQ-1", "SQ-3"}) == "SQ-1"      # SQ-2 technically rejected
    assert lowest_offer(cells, {"SQ-3"}) is None                 # only an unpriced offer left


def test_only_accepted_offers_are_usable():
    assert tech_group("Acceptable") == "acceptable"
    assert tech_group("Acceptable with Deviation") == "acceptable"
    assert tech_group("Not Acceptable") == "rejected"
    assert tech_group("") == "pending" and tech_group("Clarification Needed") == "pending"


def test_payment_due_state():
    today = "2026-12-22"
    assert due_state("2026-12-01", 100, today) == "overdue"
    assert due_state("2026-12-25", 100, today) == "due_soon"
    assert due_state("2027-02-01", 100, today) == "upcoming"
    assert due_state("2026-12-01", 0, today) == "paid"
    assert due_state(None, 50, today) == "no_date"


def test_commission_tax_rules_and_net():
    from ipsol_comms.services.costing_calc import commission_net, commission_tax_rule
    assert commission_tax_rule("NGT", "China")["template"] == "UAE VAT Zero - NGT"
    assert commission_tax_rule("NGT", "United Arab Emirates")["sales_tax_rate"] == 5.0
    assert commission_tax_rule("IPSOL", "Germany")["income_tax_rate"] == 1.0
    assert commission_tax_rule("IPSOL", "Pakistan")["income_tax_rate"] == 12.0
    on_top = commission_net(1000, 16, False, 1)          # tax charged on top
    assert on_top["invoice_total"] == 1160 and on_top["sales_tax"] == 160 and on_top["net_commission"] == 988.4
    inside = commission_net(1160, 16, True, 1)           # agreed amount already includes the tax
    assert inside["sales_tax"] == 160 and inside["net_commission"] == 988.4
