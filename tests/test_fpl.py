"""Run with: python -m unittest discover tests"""

import unittest
from datetime import datetime, timezone

import numpy as np

from backend.app.fpl.odds import implied_goals, parse
from backend.app.fpl.optimizer import DISCOUNT, SQUAD, best_squad, lineup, squad_points
from backend.app.fpl.planner import plan_transfers
from backend.app.fpl.projections import expected_steps
from backend.app.fpl.reasons import confidence, realistic
from backend.app.fpl.service import availability, return_date
from types import SimpleNamespace

from backend.app.fpl.client import FplError
from backend.app.model import score_matrix
from backend.app.fpl.team import apply_edits, free_transfers, picked_lineup, selling_price

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


def league(seed: int = 0, n_per: int = 12):
    """A made-up player pool plus a legal squad."""
    rng = np.random.default_rng(seed)
    pos = np.repeat([1, 2, 3, 4], n_per)
    team = np.arange(len(pos)) % 13
    price = np.round(rng.uniform(4, 10, len(pos)), 1)
    xp = np.clip(price[:, None] * 0.5 + rng.normal(0, 1.2, (len(pos), 3)), 0, None)
    squad = np.concatenate([np.flatnonzero(pos == p)[:k] for p, k in SQUAD.items()])
    return xp, pos, team, price, squad


def week(event, transfers=0):
    return {"event": event, "event_transfers": transfers}


class Rules(unittest.TestCase):
    def test_selling_price_keeps_half_the_rise(self):
        self.assertEqual(selling_price(50, 53), 51)
        self.assertEqual(selling_price(50, 54), 52)
        self.assertEqual(selling_price(50, 47), 47)

    def test_free_transfers_bank_to_five(self):
        self.assertEqual(free_transfers({"chips": [], "current": [week(g) for g in range(1, 10)]}), 5)
        self.assertEqual(free_transfers({"chips": [], "current": [week(1), week(2, 3)]}), 1)

    def test_chip_week_leaves_free_transfers_unchanged(self):
        h = {"chips": [{"event": 3, "name": "wildcard"}], "current": [week(1), week(2), week(3, 9)]}
        self.assertEqual(free_transfers(h), 2)


class PickedLineup(unittest.TestCase):
    def test_auto_subs_are_reversed(self):
        picks = [{"element": i, "position": i, "is_captain": i == 9, "is_vice_captain": i == 3} for i in range(1, 16)]
        picks[4]["element"], picks[12]["element"] = 13, 5      # 13 came on for 5
        got = picked_lineup({"picks": picks, "automatic_subs": [{"element_in": 13, "element_out": 5}]})
        self.assertEqual(got["starters"], list(range(1, 12)))
        self.assertEqual(got["bench"], [12, 13, 14, 15])
        self.assertEqual((got["captain"], got["vice"]), (9, 3))


class EnteredTransfers(unittest.TestCase):
    def setUp(self):
        self.s = SimpleNamespace(index={i: i for i in range(4)}, players=[
            {"web_name": n, "element_type": p, "now_cost": c, "team": i} for i, (n, p, c) in enumerate([("A", 4, 67), ("B", 4, 79), ("C", 3, 60), ("D", 4, 55)])])
        self.team = SimpleNamespace(squad=[0, 2], sell={0: 6.4, 2: 6.0}, bank=2.6, free_transfers=2, pending=[], hits_taken=0)

    def test_prices_you_type_set_the_bank(self):
        t = apply_edits(self.s, self.team, [{"out": 0, "in": 1, "sold": 6.5, "paid": 7.8}], None, None)
        self.assertEqual((t.bank, t.free_transfers, t.squad), (1.3, 1, [1, 2]))
        self.assertEqual(t.sell[1], 7.8)          # a £0.1m rise is not yet profit

    def test_position_must_match(self):
        with self.assertRaises(FplError):
            apply_edits(self.s, self.team, [{"out": 2, "in": 1}], None, None)


class Availability(unittest.TestCase):
    def test_dates(self):
        self.assertEqual(return_date("Ankle injury - Expected back 16 Jan", NOW), datetime(2027, 1, 16, tzinfo=timezone.utc))
        self.assertEqual(return_date("Suspended until 30 Dec", NOW), datetime(2026, 12, 30, tzinfo=timezone.utc))
        self.assertIsNone(return_date("Knee injury - Unknown return date", NOW))

    def test_suspended_player_returns_at_full_chance(self):
        p = {"status": "s", "chance_of_playing_next_round": 0, "news": "Suspended until 30 Dec"}
        kicks = [datetime(2026, 12, 26, tzinfo=timezone.utc), datetime(2026, 12, 30, tzinfo=timezone.utc)]
        self.assertEqual(availability(p, kicks, NOW), [0.0, 1.0])

    def test_ban_risk_costs_one_match_and_ends_after_gw19(self):
        p = {"status": "a", "chance_of_playing_next_round": None, "news": "", "yellow_cards": 4, "minutes": 1350, "scout_risks": [{"property": "suspension_risk"}]}
        got = availability(p, [NOW] * 5, NOW, [17, 18, 19, 20, 21])
        self.assertEqual((got[0], got[4]), (1.0, 1.0))
        self.assertTrue(0.6 < got[1] < got[2] < got[3] < 1)


class Odds(unittest.TestCase):
    def test_favourite_and_total_goals_are_recovered(self):
        m = score_matrix(2.1, 0.9)
        i, j = np.indices(m.shape)
        margin = 1.05
        prices = [1 / (margin * p) for p in (np.tril(m, -1).sum(), np.trace(m), np.triu(m, 1).sum(), m[(i + j) > 2].sum(), m[(i + j) < 3].sum())]
        h, a = implied_goals(*prices)
        self.assertAlmostEqual(h, 2.1, places=1)
        self.assertAlmostEqual(a, 0.9, places=1)

    def test_bad_rows_are_skipped(self):
        self.assertEqual(parse("Div,HomeTeam,AwayTeam,AvgH\nE0,Arsenal,Chelsea,\nE1,Derby,Stoke,2"), {})


class Trust(unittest.TestCase):
    def test_bigger_plans_are_discounted_more(self):
        self.assertEqual(realistic(5, 1), 5)
        self.assertLess(realistic(10, 2), 10)
        self.assertGreater(confidence(6, 1), confidence(6, 2))
        self.assertAlmostEqual(confidence(0, 1), 0.5)


class Optimiser(unittest.TestCase):
    def test_lineup_is_legal(self):
        xp, pos, *_, squad = league()
        x = lineup(squad, xp[:, 0], pos)
        counts = [int((pos[x.starters] == p).sum()) for p in (1, 2, 3, 4)]
        self.assertEqual((sum(counts), counts[0]), (11, 1))
        self.assertTrue(counts[1] >= 3 and counts[2] >= 2 and counts[3] >= 1)
        self.assertEqual(sorted([*x.starters, *x.bench]), sorted(squad.tolist()))
        self.assertEqual(x.captain, max(x.starters, key=lambda i: xp[i, 0]))

    def test_single_transfer_matches_brute_force(self):
        for seed in range(6):
            xp, pos, team, price, squad = league(seed)
            allowed, bank = np.ones(len(pos), bool), 1.0
            w = DISCOUNT ** np.arange(3)
            best = 0.0
            for o in squad:
                for i in np.flatnonzero(pos == pos[o]):
                    new = np.where(squad == o, i, squad)
                    if i in squad or price[i] > bank + price[o] or np.bincount(team[new]).max() > 3:
                        continue
                    best = max(best, float((w * (squad_points(new, xp, pos) - squad_points(squad, xp, pos))).sum()))
            got = best_squad(xp, pos, team, price, allowed, bank, squad, price, 1)
            gain = float((w * (squad_points(got, xp, pos) - squad_points(squad, xp, pos))).sum())
            # The solver averages bench cover, so allow a small difference.
            self.assertGreaterEqual(gain, best - 0.6, f"seed {seed}")

    def test_full_rebuild_respects_every_rule(self):
        xp, pos, team, price, _ = league(3)
        got = best_squad(xp, pos, team, price, np.ones(len(pos), bool), 90.0)
        self.assertLessEqual(price[got].sum(), 90.001)
        self.assertLessEqual(np.bincount(team[got]).max(), 3)
        self.assertEqual({p: int((pos[got] == p).sum()) for p in SQUAD}, SQUAD)

    def test_locked_player_is_kept(self):
        xp, pos, team, price, _ = league(3)
        worst = int(np.argmin(np.where(pos == 3, xp.sum(1), 99)))
        self.assertIn(worst, best_squad(xp, pos, team, price, np.ones(len(pos), bool), 95.0, locked=(worst,)))

    def test_plan_obeys_the_rules_every_week(self):
        for seed in range(3):
            xp, pos, team, price, squad = league(seed)
            weeks = plan_transfers(xp, pos, team, price, price, np.ones(len(pos), bool), squad, 1.0, 1, 6, 1.5)
            free, cash, held = 1, 1.0, set(squad.tolist())
            for w in weeks:
                held = (held - set(w.outs)) | set(w.ins)
                cash += price[w.outs].sum() - price[w.ins].sum()
                self.assertEqual(held, set(w.squad.tolist()))
                self.assertEqual({p: int((pos[w.squad] == p).sum()) for p in SQUAD}, SQUAD)
                self.assertLessEqual(np.bincount(team[w.squad]).max(), 3)
                self.assertGreaterEqual(cash, -0.001)
                self.assertEqual((w.free_before, w.hits), (free, max(0, len(w.ins) - free)))
                free = min(5, max(0, free - len(w.ins)) + 1)

    def test_plan_saves_a_transfer_when_only_a_double_move_pays(self):
        # A star costs more than any single sale can fund, so the plan must bank one transfer first.
        xp, pos, team, price, squad = league(1)
        xp, price = np.full_like(xp, 2.0), np.full_like(price, 5.0)
        star = next(i for i in np.flatnonzero(pos == 4) if i not in squad)
        saver = next(i for i in np.flatnonzero(pos == 3) if i not in squad)
        xp[star], price[star], price[saver] = 9.0, 7.0, 3.0
        xp[:, 0][star] = 2.0              # no rush: the star's good run starts in week two
        starters = pos == 3
        xp[starters] = 3.0                # so downgrading a midfielder early would cost points
        xp[saver] = 0.0
        weeks = plan_transfers(xp, pos, team, price, price, np.ones(len(pos), bool), squad, 0.0, 1, 40, 1.5)
        self.assertEqual([len(w.ins) for w in weeks[:2]], [0, 2])
        self.assertIn(star, weeks[1].ins)

    def test_free_hit_week_makes_no_moves_and_banks_nothing(self):
        xp, pos, team, price, squad = league(2)
        weeks = plan_transfers(xp, pos, team, price, price, np.ones(len(pos), bool), squad, 1.0, 1, 6, 1.5, free_hit={1: 90.0, 2: 60.0}, use_chips=1)
        self.assertEqual([w.chip for w in weeks], [None, "freehit", None])
        self.assertEqual(weeks[1].ins, [])
        self.assertEqual(weeks[2].free_before, weeks[1].free_before)

    def test_an_expiring_chip_is_used_even_when_the_gain_is_poor(self):
        xp, pos, team, price, squad = league(2)
        weeks = plan_transfers(xp, pos, team, price, price, np.ones(len(pos), bool), squad, 1.0, 1, 6, 1.5, free_hit={0: 1.0, 1: 2.0}, use_chips=1)
        self.assertEqual([w.chip for w in weeks], [None, "freehit", None])

    def test_wildcard_allows_many_moves_without_hits(self):
        xp, pos, team, price, squad = league(2)
        weeks = plan_transfers(xp, pos, team, price, price, np.ones(len(pos), bool), squad, 1.0, 1, 6, 1.5, wildcard=(0, 1, 2), use_chips=1)
        wild = next(w for w in weeks if w.chip == "wildcard")
        self.assertGreater(len(wild.ins), 5)
        self.assertEqual(wild.hits, 0)


class Maths(unittest.TestCase):
    def test_expected_steps(self):
        rng = np.random.default_rng(1)
        self.assertAlmostEqual(float(expected_steps(np.array([3.0]), 3)[0]), float((rng.poisson(3, 200000) // 3).mean()), places=2)


if __name__ == "__main__":
    unittest.main()
