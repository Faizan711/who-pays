"""Decide who pays. The model proposes terms; this code checks and calculates.

Nothing here calls a model or the network. A term counts only if its quote is
really on the cited page and every number taken from it appears in that quote.
Money is in whole cents.
"""
import re
from dataclasses import dataclass, field
from datetime import date, timedelta

LIKELY = "likely"
NO = "no"
NOT_WORTH_IT = "not_worth_it"
TOO_LATE = "too_late"
NEEDS_INFO = "needs_info"
UNPROVEN = "unproven"
ORDER = [LIKELY, NEEDS_INFO, UNPROVEN, TOO_LATE, NOT_WORTH_IT, NO]
MIN_QUOTE = 15


@dataclass(frozen=True)
class Incident:
    item: str
    cause: str
    happened: date | None
    cost: int | None
    purchased: date | None = None


@dataclass(frozen=True)
class Quote:
    page: int
    text: str


@dataclass(frozen=True)
class Term:
    """A number read from a policy, with the sentence it came from."""
    value: int
    quote: Quote


@dataclass(frozen=True)
class Proposal:
    doc: str
    covered: bool
    reason: Quote | None
    purchase_window_days: Term | None = None
    claim_within_days: Term | None = None
    excess: Term | None = None
    limit: Term | None = None


@dataclass
class Decision:
    doc: str
    status: str
    why: str
    payout: int = 0
    deadline: date | None = None
    evidence: list = field(default_factory=list)


def _normal(text):
    for fancy, plain in {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
                         "\u2013": "-", "\u2014": "-"}.items():
        text = text.replace(fancy, plain)
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_is_real(document, quote):
    if quote is None or not 1 <= quote.page <= len(document.pages):
        return False
    wanted = _normal(quote.text)
    return len(wanted) >= MIN_QUOTE and wanted in _normal(document.pages[quote.page - 1])


def _numbers(text):
    # A section number such as "2.3" must never pass for an amount.
    text = re.sub(r"(?m)^\s*\d+(?:\.\d+)+\s+", "", text)
    return {round(float(n.replace(",", "")) * 100)
            for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def term_is_real(document, term, money):
    if money and term.value == 0:  # "No excess applies" has no digit to match
        return quote_is_real(document, term.quote) and bool(re.search(r"\bno\b", term.quote.text, re.I))
    shown = term.value if money else term.value * 100
    return (term.value >= 0 and quote_is_real(document, term.quote)
            and shown in _numbers(term.quote.text))


def dollars(cents):
    return f"${cents / 100:,.2f}".removesuffix(".00")


def decide(incident, proposal, document, today):
    def result(status, why, **extra):
        return Decision(proposal.doc, status, why, evidence=evidence, **extra)

    evidence = []
    if not quote_is_real(document, proposal.reason):
        if proposal.reason is None:
            return result(UNPROVEN, "Found nothing in this document that clearly applies.")
        return result(UNPROVEN, "The quoted clause could not be confirmed in this document.")
    evidence.append(proposal.reason)
    if not proposal.covered:
        return result(NO, "This document doesn't cover it.")

    terms = [("purchase window", proposal.purchase_window_days, False),
             ("claim deadline", proposal.claim_within_days, False),
             ("excess", proposal.excess, True), ("limit", proposal.limit, True)]
    for name, term, money in terms:
        if term is None:
            continue
        if not term_is_real(document, term, money):
            return result(UNPROVEN, f"The {name} could not be confirmed in this document.")
        if term.quote not in evidence:
            evidence.append(term.quote)

    if incident.happened is None:
        return result(NEEDS_INFO, "When did it happen?")
    if incident.happened > today:
        return result(NEEDS_INFO, "That date is in the future. When did it happen?")
    if proposal.purchase_window_days:
        if incident.purchased is None:
            return result(NEEDS_INFO, "When did you buy it?")
        if incident.purchased > incident.happened:
            return result(NEEDS_INFO, "It was bought after the incident. Which date is right?")
        last_day = incident.purchased + timedelta(days=proposal.purchase_window_days.value)
        if incident.happened > last_day:
            return result(NO, f"Cover ended on {last_day.isoformat()}.")

    deadline = None
    if proposal.claim_within_days:
        deadline = incident.happened + timedelta(days=proposal.claim_within_days.value)
        if today > deadline:
            return result(TOO_LATE, f"Claims closed on {deadline.isoformat()}.", deadline=deadline)

    if incident.cost is None:
        return result(NEEDS_INFO, "How much will it cost to fix or replace?", deadline=deadline)
    # Policies differ on whether the excess comes off before or after the limit.
    # Taking it off last gives the lower figure, so we never overpromise.
    payable = min(incident.cost, proposal.limit.value) if proposal.limit else incident.cost
    excess = proposal.excess.value if proposal.excess else 0
    payout = payable - excess
    if payout <= 0:
        return result(NOT_WORTH_IT, f"The {dollars(excess)} excess is as much as the claim or more.",
                      deadline=deadline)
    return result(LIKELY, f"About {dollars(payout)} back.", payout=payout, deadline=deadline)


def who_pays(incident, proposals, documents, today):
    decisions = [decide(incident, p, documents[p.doc], today)
                 for p in proposals if p.doc in documents]
    return sorted(decisions, key=lambda d: (ORDER.index(d.status), -d.payout, d.doc))
