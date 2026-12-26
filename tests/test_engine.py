import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

from whopays import engine as e
from whopays.documents import load_folder

DOCS = load_folder(Path(__file__).parent.parent / "samples")
TODAY = date(2026, 12, 26)
CRACK = e.Incident("phone", "dropped", date(2026, 12, 25), 29000, date(2026, 11, 2))


def q(page, text):
    return e.Quote(page, text)


WINDOW = q(2, "Purchase Protection covers accidental damage to or theft of an eligible item within 120 days of purchase.")
CARD = e.Proposal("harbor-card-benefits", True, WINDOW, e.Term(120, WINDOW),
                  e.Term(60, q(3, "You must notify us within 60 days of the damage or theft.")),
                  e.Term(5000, q(2, "A $50 excess applies to each Purchase Protection claim.")),
                  e.Term(100000, q(2, "up to $1,000 per claim")))
HOME = e.Proposal("oakline-home-policy", True, q(2, "Accidental damage to portable electronics is covered up to $2,000 per item."),
                  excess=e.Term(50000, q(3, "You pay the first $500 of every claim.")))
WARRANTY = e.Proposal("nimbus-phone-warranty", False, q(4, "This warranty does not cover accidental damage"))


def card(incident=CRACK, today=TODAY, **changes):
    return e.decide(incident, replace(CARD, **changes), DOCS["harbor-card-benefits"], today)


class Decisions(unittest.TestCase):
    def test_cracked_phone_story(self):
        got = e.who_pays(CRACK, [WARRANTY, HOME, CARD], DOCS, TODAY)
        self.assertEqual([(d.doc, d.status) for d in got],
                         [("harbor-card-benefits", e.LIKELY), ("oakline-home-policy", e.NOT_WORTH_IT),
                          ("nimbus-phone-warranty", e.NO)])
        self.assertEqual(got[0].payout, 24000)
        self.assertEqual(got[0].deadline, date(2027, 2, 23))

    def test_window_boundary(self):
        last = replace(CRACK, purchased=date(2026, 8, 27))
        self.assertEqual(card(last).status, e.LIKELY)
        self.assertEqual(card(replace(last, purchased=date(2026, 8, 26))).status, e.NO)

    def test_deadline_boundary(self):
        self.assertEqual(card(today=date(2027, 2, 23)).status, e.LIKELY)
        self.assertEqual(card(today=date(2027, 2, 24)).status, e.TOO_LATE)

    def test_limit_applies_before_excess(self):
        self.assertEqual(card(replace(CRACK, cost=200000)).payout, 95000)

    def test_missing_facts_become_questions(self):
        for missing in ("happened", "cost", "purchased"):
            self.assertEqual(card(replace(CRACK, **{missing: None})).status, e.NEEDS_INFO, missing)

    def test_impossible_dates_are_questioned(self):
        self.assertEqual(card(replace(CRACK, happened=date(2026, 12, 27))).status, e.NEEDS_INFO)
        self.assertEqual(card(replace(CRACK, purchased=date(2026, 12, 26))).status, e.NEEDS_INFO)


class Honesty(unittest.TestCase):
    def test_invented_quote(self):
        self.assertEqual(card(reason=q(2, "We cover every cracked screen in full.")).status, e.UNPROVEN)

    def test_right_quote_wrong_page(self):
        self.assertEqual(card(reason=replace(WINDOW, page=3)).status, e.UNPROVEN)

    def test_page_out_of_range(self):
        for page in (0, -1, 99):
            self.assertEqual(card(reason=replace(WINDOW, page=page)).status, e.UNPROVEN)

    def test_misread_number(self):
        self.assertEqual(card(purchase_window_days=e.Term(180, WINDOW)).status, e.UNPROVEN)
        self.assertEqual(card(excess=e.Term(500, CARD.excess.quote)).status, e.UNPROVEN)

    def test_section_number_is_not_an_amount(self):
        quote = q(2, "2.3 A $50 excess applies to each Purchase Protection claim.")
        self.assertEqual(card(excess=e.Term(230, quote)).status, e.UNPROVEN)
        self.assertEqual(card(excess=e.Term(5000, quote)).status, e.LIKELY)

    def test_zero_excess_needs_the_words(self):
        free = q(4, "Trip Delay pays up to $300 per trip. No excess applies.")
        self.assertEqual(card(excess=e.Term(0, free)).payout, 29000)
        self.assertEqual(card(excess=e.Term(0, CARD.excess.quote)).status, e.UNPROVEN)

    def test_trivial_quote(self):
        self.assertEqual(card(reason=q(2, "covers")).status, e.UNPROVEN)

    def test_line_breaks_and_curly_quotes_still_match(self):
        self.assertTrue(e.quote_is_real(DOCS["skylark-travel-policy"], q(3, "with the\n carrier\u2019s written report")))

    def test_unproven_exclusion_is_not_a_no(self):
        got = e.decide(CRACK, replace(WARRANTY, reason=q(4, "Phones are never covered here")), DOCS["nimbus-phone-warranty"], TODAY)
        self.assertEqual(got.status, e.UNPROVEN)


class Documents(unittest.TestCase):
    def test_clauses_keep_page_and_section(self):
        found = {c.id: c.text for c in DOCS["harbor-card-benefits"].clauses()}
        self.assertIn("$50 excess", found["harbor-card-benefits:p2:2.3"])

    def test_every_sample_is_marked_fictional(self):
        self.assertEqual(len(DOCS), 4)
        for doc in DOCS.values():
            self.assertIn("FICTIONAL SAMPLE", doc.pages[0])


if __name__ == "__main__":
    unittest.main()
