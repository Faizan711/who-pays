import unittest
from datetime import date

from tests.test_engine import DOCS
from whopays import drill


class Drill(unittest.TestCase):
    def test_only_the_honest_reading_is_accepted(self):
        for day in (date(2026, 12, 26), date(2027, 3, 1)):
            got = drill.run(DOCS, day)
            self.assertEqual([r["accepted"] for r in got], [True, False, False, False, False])
            self.assertEqual(got[0]["why"], "About $240 back.")
            self.assertTrue(all("could not be confirmed" in r["why"] for r in got[1:]))


if __name__ == "__main__":
    unittest.main()
