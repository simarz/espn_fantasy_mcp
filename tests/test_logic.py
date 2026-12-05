import unittest
from types import SimpleNamespace

from logic import best_swaps, counts, effective_games, form_avg, playing_per_day, week_points


class TestLogic(unittest.TestCase):
    def test_cap_applies_per_day(self):
        # 12 players on day 1 (2 over the cap), 3 on day 2.
        games = {f"p{i}": [1] for i in range(12)} | {"a": [2], "b": [2], "c": [2]}
        self.assertEqual(effective_games(games, 10), 10 + 3)

    def test_counts_days_per_player(self):
        games = {"a": [1, 2, 3], "b": [2]}
        self.assertEqual(playing_per_day(games), {1: 1, 2: 2, 3: 1})
        self.assertEqual(effective_games(games, 10), 4)

    def test_empty(self):
        self.assertEqual(effective_games({}, 10), 0)

    def test_out_and_ir_skipped_dtd_kept(self):
        p = lambda inj, slot="PG": SimpleNamespace(injuryStatus=inj, lineupSlot=slot)
        self.assertTrue(counts(p("ACTIVE")))
        self.assertTrue(counts(p("DAY_TO_DAY")))
        self.assertFalse(counts(p("OUT")))
        self.assertFalse(counts(p("ACTIVE", "IR")))

    def test_form_avg(self):
        p = lambda recent: SimpleNamespace(year=2027, avg_points=30.0, stats={"2027_last_15": {"applied_avg": recent}})
        self.assertEqual(form_avg(p(40.0)), 36.0)  # 0.6*40 + 0.4*30
        self.assertEqual(form_avg(p(0)), 30.0)  # no recent games: season only

    def test_week_points_starts_best_each_day(self):
        # Day 1: 11 players, the 5-pt one sits. Day 2: one player.
        lines = [(20.0, [1])] * 10 + [(5.0, [1]), (8.0, [2])]
        self.assertEqual(week_points(lines, 10), 200 + 8)

    def test_swap_only_gains_on_open_slots(self):
        # Day 1 is full (10 x 20-pt starters); day 2 has open slots.
        roster = {f"s{i}": (20.0, [1]) for i in range(10)} | {"weak": (10.0, [1])}
        pickups = {"full_day": (15.0, [1]), "open_day": (12.0, [2])}
        moves = best_swaps(roster, ["weak"], pickups, max_adds=3, slots=10)
        # weak never started (day 1 full), so dropping him costs 0; open_day adds 12 on day 2.
        self.assertEqual(moves, [{"drop": "weak", "pickup": "open_day", "net_games": 1, "expected_gain": 12.0}])

    def test_no_swap_when_nothing_helps(self):
        roster = {"a": (30.0, [1, 2])}
        self.assertEqual(best_swaps(roster, ["a"], {"b": (10.0, [1])}, max_adds=2, slots=10), [])


if __name__ == "__main__":
    unittest.main()
