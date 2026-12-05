import unittest
from types import SimpleNamespace

from logic import (
    all_play, best_lineup, best_swaps, counts, effective_games, form_avg, game_sd, keepers, long_term, playing_per_day,
    replacement_level, roster_strength, week_points, win_probability,
)

UT = ("UT",) * 10  # ten slots anyone can fill


def line(avg, days, slots=("UT",)):
    return (avg, days, set(slots))


class TestLogic(unittest.TestCase):
    def test_cap_applies_per_day(self):
        # 12 players on day 1 (2 over the cap), 3 on day 2.
        lines = [line(0, [1])] * 12 + [line(0, [2])] * 3
        self.assertEqual(effective_games(lines, UT), 10 + 3)

    def test_counts_days_per_player(self):
        games = {"a": [1, 2, 3], "b": [2]}
        self.assertEqual(playing_per_day(games), {1: 1, 2: 2, 3: 1})
        self.assertEqual(effective_games([line(0, d) for d in games.values()], UT), 4)

    def test_empty(self):
        self.assertEqual(effective_games([], UT), 0)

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
        lines = [line(20.0, [1])] * 10 + [line(5.0, [1]), line(8.0, [2])]
        self.assertEqual(week_points(lines, UT), 200 + 8)

    def test_swap_only_gains_on_open_slots(self):
        # Day 1 is full (10 x 20-pt starters); day 2 has open slots.
        roster = {f"s{i}": line(20.0, [1]) for i in range(10)} | {"weak": line(10.0, [1])}
        pickups = {"full_day": line(15.0, [1]), "open_day": line(12.0, [2])}
        moves = best_swaps(roster, ["weak"], pickups, max_adds=3, slots=UT)
        # weak never started (day 1 full), so dropping him costs 0; open_day adds 12 on day 2.
        self.assertEqual(moves, [{"drop": "weak", "pickup": "open_day", "net_games": 1, "expected_gain": 12.0}])

    def test_no_swap_when_nothing_helps(self):
        roster = {"a": line(30.0, [1, 2])}
        self.assertEqual(best_swaps(roster, ["a"], {"b": line(10.0, [1])}, max_adds=2, slots=UT), [])

    def test_lineup_moves_flexible_player_to_fit_another(self):
        # A (C or UT) grabs C first; B (C only) still starts because A shifts to UT.
        self.assertEqual(best_lineup([(30.0, {"C", "UT"}), (20.0, {"C"})], ["C", "UT"]), [0, 1])

    def test_lineup_respects_positions(self):
        # Three centers, one C slot + one UT: only two can start, the best two.
        centers = [(10.0, {"C", "UT"}), (30.0, {"C", "UT"}), (20.0, {"C", "UT"})]
        self.assertEqual(best_lineup(centers, ["PG", "C", "UT"]), [1, 2])

    def test_pickup_must_fit_an_open_slot(self):
        # Day 2 has an open PG slot only: a center pickup adds nothing, a guard does.
        slots = ["PG", "C"]
        roster = {"big": line(30.0, [1, 2], ["C"]), "weak": line(5.0, [1], ["PG"])}
        pickups = {"center": line(25.0, [2], ["C"]), "guard": line(10.0, [2], ["PG"])}
        moves = best_swaps(roster, ["weak"], pickups, max_adds=1, slots=slots)
        self.assertEqual([m["pickup"] for m in moves], ["guard"])

    def test_long_term_uses_projection_through_a_slump(self):
        p = lambda avg, proj: SimpleNamespace(avg_points=avg, projected_avg_points=proj)
        self.assertEqual(long_term(p(27.4, 37.4)), 37.4)  # slumping lead scorer
        self.assertEqual(long_term(p(26.7, 0)), 26.7)  # no ESPN projection

    def test_keepers(self):
        p = lambda name, avg, proj=0: SimpleNamespace(name=name, avg_points=avg, projected_avg_points=proj)
        roster = [p(f"star{i}", 40.0) for i in range(6)] + [p("slump", 27.0, 37.0), p("filler", 20.0), p("hold", 18.0)]
        # star0-5: top 6. slump: 37 long-term is above replacement. hold: named. filler: replaceable.
        self.assertEqual(keepers(roster, 26.0, ["hold"]), {f"star{i}" for i in range(6)} | {"slump", "hold"})

    def test_all_play(self):
        # c has an extra (unfinished) week that must be ignored.
        scores = {"a": [100, 90], "b": [80, 90], "c": [120, 70, 999]}
        # Week 1: c > a > b. Week 2: a = b > c.
        self.assertEqual(all_play(scores), {"a": (2, 1, 1), "b": (1, 2, 1), "c": (2, 2, 0)})

    def test_roster_strength_skips_injured_and_fits_slots(self):
        p = lambda avg, slots, inj="ACTIVE": SimpleNamespace(
            avg_points=avg, projected_avg_points=0, eligibleSlots=set(slots), injuryStatus=inj, lineupSlot="BE")
        roster = [p(50.0, ["C"], "OUT"), p(40.0, ["C"]), p(30.0, ["C"]), p(20.0, ["PG"])]
        # The OUT star doesn't count; one C slot means the 30-pt center sits.
        self.assertEqual(roster_strength(roster, ["PG", "C"]), 60.0)

    def test_replacement_level_ignores_a_few_outliers(self):
        p = lambda avg: SimpleNamespace(avg_points=avg, projected_avg_points=0)
        fas = [p(40.0), p(35.0)] + [p(20.0 - i) for i in range(20)]  # 2 standouts, then depth from 20 down
        self.assertEqual(replacement_level(fas), 13.0)  # 10th best
        self.assertEqual(replacement_level(fas[:3]), 20.0)  # thin wire: the worst one
        self.assertEqual(replacement_level([]), 0.0)

    def test_game_sd(self):
        self.assertAlmostEqual(game_sd([10, 20, 30, 40, 50], 30), 15.811, places=3)
        self.assertEqual(game_sd([30, 30], 40), 14.0)  # under 5 games: 35% of avg

    def test_win_probability(self):
        self.assertEqual(win_probability(0, 100), 0.5)
        self.assertAlmostEqual(win_probability(10, 100), 0.8413, places=4)  # +1 sd
        self.assertAlmostEqual(win_probability(-10, 100), 1 - 0.8413, places=4)
        self.assertEqual(win_probability(5, 0), 1.0)


if __name__ == "__main__":
    unittest.main()
