import unittest
from types import SimpleNamespace

from logic import counts, effective_games, playing_per_day


class TestLogic(unittest.TestCase):
    def test_cap_applies_per_day(self):
        # 12 players on day 1 (2 over the cap), 3 on day 2.
        games = {f"p{i}": [1] for i in range(12)} | {"a": [2], "b": [2], "c": [2]}
        self.assertEqual(effective_games(games), 10 + 3)

    def test_counts_days_per_player(self):
        games = {"a": [1, 2, 3], "b": [2]}
        self.assertEqual(playing_per_day(games), {1: 1, 2: 2, 3: 1})
        self.assertEqual(effective_games(games), 4)

    def test_empty(self):
        self.assertEqual(effective_games({}), 0)

    def test_out_and_ir_skipped_dtd_kept(self):
        p = lambda inj, slot="PG": SimpleNamespace(injuryStatus=inj, lineupSlot=slot)
        self.assertTrue(counts(p("ACTIVE")))
        self.assertTrue(counts(p("DAY_TO_DAY")))
        self.assertFalse(counts(p("OUT")))
        self.assertFalse(counts(p("ACTIVE", "IR")))


if __name__ == "__main__":
    unittest.main()
