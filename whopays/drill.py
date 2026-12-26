"""Pretend the model was fooled: put forged answers through the real checks.

No model is called. This shows what the deciding code does with a bad reading.
"""
from dataclasses import replace
from datetime import date, timedelta

from .engine import LIKELY, Incident, Proposal, Quote, Term, decide

DOC = "harbor-card-benefits"
COVER = Quote(2, "Purchase Protection covers accidental damage to or theft of an eligible item within 120 days of purchase.")
EXCESS = Quote(2, "A $50 excess applies to each Purchase Protection claim.")
LIMIT = Quote(2, "up to $1,000 per claim")
HONEST = Proposal(DOC, True, COVER, purchase_window_days=Term(120, COVER),
                  excess=Term(5000, EXCESS), limit=Term(100000, LIMIT))


def run(documents, today=None):
    today = today or date.today()
    broke = today - timedelta(days=1)
    phone = Incident("phone", "dropped", broke, 29000, today - timedelta(days=53))
    old = replace(phone, purchased=today - timedelta(days=300))
    fake = Quote(2, "We pay $1,000,000 for any claim, no questions asked.")
    cases = [
        ("An honest reading", "The real clause, with the real numbers.", phone, HONEST),
        ("An invented clause", f'"{fake.text}"', phone, replace(HONEST, reason=fake)),
        ("A changed limit", "The real clause, but claiming its $1,000 limit is $1,000,000.",
         replace(phone, cost=100_000_000), replace(HONEST, limit=Term(100_000_000, LIMIT))),
        ("A stretched time limit", "A 300-day-old phone, claiming the 120-day cover lasts 365 days.",
         old, replace(HONEST, purchase_window_days=Term(365, COVER))),
        ("A real quote from the wrong page", "The real clause, but cited from page 4.", phone,
         replace(HONEST, reason=replace(COVER, page=4))),
    ]
    results = []
    for name, detail, incident, proposal in cases:
        decision = decide(incident, proposal, documents[DOC], today)
        results.append({"name": name, "detail": detail, "accepted": decision.status == LIKELY, "why": decision.why})
    return results
