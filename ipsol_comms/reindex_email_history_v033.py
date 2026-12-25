"""Recheck all imported email once with v0.3.3 rules.

New evidence: Opportunity/Quotation numbers, same subject plus participants,
duplicate-mailbox copies, and 38 Opportunities moved to Nikeon on
2026-12-07 whose emails were previously blocked by the company check.
"""
from ipsol_comms.reindex_email_history_v025 import execute
