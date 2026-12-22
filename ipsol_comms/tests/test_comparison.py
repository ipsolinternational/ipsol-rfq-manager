from ipsol_comms.services.costing_calc import lowest_offer, tech_group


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
