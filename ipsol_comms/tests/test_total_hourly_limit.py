import unittest
from ipsol_comms.services.policy import allow_attempt

P = "proc@ngt-fzco.ae"


class TestTotalHourlyLimit(unittest.TestCase):
    def test_rfq_blocked_when_replies_fill_total(self):
        rows = [(P, "Direct", 1)] * 40 + [(P, "Initial", 1)] * 80
        self.assertFalse(allow_attempt(rows, P, "Initial"))
        self.assertFalse(allow_attempt(rows, P, "Direct"))

    def test_under_total_allowed(self):
        rows = [(P, "Direct", 1)] * 38 + [(P, "Initial", 1)] * 81
        self.assertTrue(allow_attempt(rows, P, "Direct"))
        rows = [(P, "Direct", 1)] * 38 + [(P, "Initial", 1)] * 80
        self.assertTrue(allow_attempt(rows, P, "Initial"))

    def test_other_domain_not_counted(self):
        rows = [("sales@ipsol-intl.com", "Direct", 1)] * 60
        self.assertTrue(allow_attempt(rows, P, "Initial"))

    def test_multi_recipient_counts(self):
        rows = [(P, "Initial", 1)] * 118
        self.assertFalse(allow_attempt(rows, P, "Direct", new_recipients=3))


if __name__ == "__main__":
    unittest.main()
