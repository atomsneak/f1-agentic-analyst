#!/usr/bin/env python3
"""Unit and integration tests for deterministic tyre degradation & pit-window rejoin."""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import analysis  # noqa: E402
import archive  # noqa: E402
import stint_analytics as sa  # noqa: E402
import store  # noqa: E402


class TheilSenTest(unittest.TestCase):
    def test_exact_linear_slope(self):
        pts = [(i, 80.0 + 0.08 * i) for i in range(1, 11)]
        got = sa.theil_sen_slope(pts)
        self.assertIsNotNone(got)
        self.assertAlmostEqual(got, 0.08, places=4)

    def test_robust_against_single_outlier(self):
        pts = [(i, 80.0 + 0.05 * i) for i in range(1, 10)]
        pts.append((10, 110.0))  # SC / pit outlier
        got = sa.theil_sen_slope(pts)
        self.assertIsNotNone(got)
        self.assertLess(abs(got - 0.05), 0.02)

    def test_too_few_points_returns_none(self):
        self.assertIsNone(sa.theil_sen_slope([]))
        self.assertIsNone(sa.theil_sen_slope([(1, 80.0)]))


class CleanStintLapsTest(unittest.TestCase):
    def test_filters_outlap_and_sc_slow_laps(self):
        pairs = [(1, 85.0), (2, 80.0), (3, 80.1), (4, 80.2), (5, 102.0), (6, 80.3)]
        cleaned = sa.clean_stint_laps(pairs)
        laps = [l for l, _ in cleaned]
        self.assertNotIn(1, laps)
        self.assertNotIn(5, laps)
        self.assertEqual(laps, [2, 3, 4, 6])


class DegradationTest(unittest.TestCase):
    def test_fuel_corrected_slope_turns_flat_stint_positive(self):
        times = {"1": {lap: 80.0 for lap in range(1, 11)}}
        meta = {"1": {"code": "VER", "stints": [{"compound": "MEDIUM", "laps": 10}]}}
        res = sa.stint_degradation(times, meta, total_laps=None)
        self.assertEqual(len(res["stints"]), 1)
        st = res["stints"][0]
        self.assertAlmostEqual(st["raw_slope"], 0.0, places=4)
        self.assertAlmostEqual(st["deg"], -sa.DEFAULT_FUEL_SLOPE, places=4)
        self.assertEqual(st["confidence"], "solid")

    def test_short_stints_skipped_and_provisional_tagged(self):
        times = {
            "1": {1: 80.0, 2: 80.1, 3: 80.2},                                 # 3 laps -> skip
            "4": {l: 80.0 + 0.05 * l for l in range(1, 6)},                   # 5 laps -> provisional
            "16": {l: 80.0 + 0.02 * l for l in range(1, 11)},                 # 10 laps -> solid
        }
        meta = {
            "1": {"code": "A", "stints": [{"compound": "SOFT", "laps": 3}]},
            "4": {"code": "B", "stints": [{"compound": "SOFT", "laps": 5}]},
            "16": {"code": "C", "stints": [{"compound": "SOFT", "laps": 10}]},
        }
        res = sa.stint_degradation(times, meta)
        by_code = {s["code"]: s for s in res["stints"]}
        self.assertNotIn("A", by_code)
        self.assertEqual(by_code["B"]["confidence"], "provisional")
        self.assertEqual(by_code["C"]["confidence"], "solid")
        self.assertEqual(res["compounds"]["SOFT"]["stints"], 2)
        self.assertEqual(res["compounds"]["SOFT"]["solid_stints"], 1)


class PitWindowTest(unittest.TestCase):
    def test_leader_rejoin_and_lapped_ignored(self):
        rows = [
            {"pos": 1, "code": "VER", "gap": "LEADER"},
            {"pos": 2, "code": "NOR", "gap": "+5.000"},
            {"pos": 3, "code": "LEC", "gap": "+15.000"},
            {"pos": 4, "code": "PIA", "gap": "+25.000"},
            {"pos": 5, "code": "RUS", "gap": "+1 LAP"},
        ]
        rejoins = sa.pit_window_rejoin(rows, pit_loss=22.0, limit=3)
        ver = rejoins[0]
        self.assertEqual(ver["code"], "VER")
        self.assertEqual(ver["rejoin_pos"], 3)
        self.assertEqual(ver["ahead_code"], "LEC")
        self.assertEqual(ver["behind_code"], "PIA")
        self.assertNotIn("RUS", [r["code"] for r in rejoins])

    def test_non_race_session_returns_empty_block(self):
        snap = {
            "session": "Qualifying",
            "rows": [
                {"pos": 1, "code": "VER", "gap": "LEADER"},
                {"pos": 2, "code": "NOR", "gap": "+0.1"},
                {"pos": 3, "code": "LEC", "gap": "+0.2"},
            ],
        }
        self.assertEqual(sa.pit_window_block(snap), "")


class IntegrationTest(unittest.TestCase):
    def _temp_db(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        old = (store.DATA_DIR, store.DB_PATH)
        store.DATA_DIR = pathlib.Path(tmp.name)
        store.DB_PATH = os.path.join(tmp.name, "deg.db")
        self.addCleanup(lambda: setattr(store, "DATA_DIR", old[0]))
        self.addCleanup(lambda: setattr(store, "DB_PATH", old[1]))
        store.init_db()
        analysis._pos_memo.clear()
        self.addCleanup(analysis._pos_memo.clear)

    def test_context_text_and_archive_series_include_degradation_and_pit_window(self):
        self._temp_db()
        rid = store.upsert_race("deg-race", meeting="Demo GP", official="Demo GP",
                                session="Race", year=2026,
                                start_date="2026-11-01T14:00:00",
                                end_date="2026-11-01T16:00:00", meeting_key=77)
        store.update_race_state(rid, total_laps=50, final_status="Ends")
        laps = []
        for lap in range(1, 11):
            laps.append(("1", lap, 80.0 + 0.04 * lap))
            laps.append(("4", lap, 80.5 + 0.06 * lap))
            laps.append(("16", lap, 82.6 + 0.03 * lap))
            store.put_frame(rid, lap, {
                "meeting": "Demo GP", "session": "Race", "lap": lap, "total": 50,
                "rows": [
                    {"pos": 1, "num": "1", "code": "VER", "gap": "LEADER", "int": "",
                     "laps": lap, "last": 80.0 + 0.04 * lap, "best": 80.0, "pit": 0,
                     "tyre": "MEDIUM", "tyre_age": lap,
                     "stints": [{"compound": "MEDIUM", "laps": lap}], "team": "RBR", "color": "3671C6"},
                    {"pos": 2, "num": "4", "code": "NOR", "gap": "+5.000", "int": "+5.000",
                     "laps": lap, "last": 80.5 + 0.06 * lap, "best": 80.5, "pit": 0,
                     "tyre": "MEDIUM", "tyre_age": lap,
                     "stints": [{"compound": "MEDIUM", "laps": lap}], "team": "MCL", "color": "FF8000"},
                    {"pos": 3, "num": "16", "code": "LEC", "gap": "+26.000", "int": "+21.000",
                     "laps": lap, "last": 82.6 + 0.03 * lap, "best": 82.6, "pit": 0,
                     "tyre": "HARD", "tyre_age": lap,
                     "stints": [{"compound": "HARD", "laps": lap}], "team": "FER", "color": "E80020"},
                ],
            })
        store.put_lap_times(rid, laps)

        snap = analysis.archived_snapshot(rid, 10)
        brief = analysis.context_text(snap)
        self.assertIn("LASTİK AŞINMASI", brief)
        self.assertIn("PİT PENCERESİ", brief)
        self.assertIn("MEDIUM", brief)

        series = archive.build_series(rid)
        self.assertIn("degradation", series)
        self.assertIn("MEDIUM", series["degradation"]["compounds"])
        self.assertGreaterEqual(len(series["degradation"]["stints"]), 2)
        self.assertIn("track", series)


class QualifyingProjectionTest(unittest.TestCase):
    def test_push_lap_projection_and_knockout_flag(self):
        rows = [
            {"code": "VER", "pos": 1, "best": 80.0, "s1": 24.8, "s2": None, "s3": None,
             "bs1": 25.0, "bs2": 31.0, "bs3": 24.0},
            {"code": "NOR", "pos": 2, "best": 80.2, "s1": 25.1, "s2": 31.2, "s3": None,
             "bs1": 25.1, "bs2": 31.1, "bs3": 24.0},
            {"code": "OUT", "pos": 3, "best": 80.0, "s1": 35.0, "s2": None, "s3": None,
             "bs1": 25.0, "bs2": 31.0, "bs3": 24.0},  # slow out-lap -> skipped
        ]
        projs = sa.qualifying_projection(rows, session_phase="Q1")
        codes = [p["code"] for p in projs]
        self.assertEqual(codes, ["VER", "NOR"])
        self.assertAlmostEqual(projs[0]["proj_time"], 79.8, places=3)
        self.assertAlmostEqual(projs[0]["delta"], -0.2, places=3)
        self.assertFalse(projs[0]["at_risk"])
        blk = sa.qualifying_proj_block({"session": "Qualifying", "rows": rows})
        self.assertIn("SIRALAMA PROJEKSİYONU", blk)
        self.assertIn("VER P1", blk)
        self.assertEqual(sa.qualifying_proj_block({"session": "Race", "rows": rows}), "")


class BacktestTest(unittest.TestCase):
    def test_frozen_clock_backtest_scores_post_freeze_laps(self):
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
        import backtest_deg

        # True linear stint: 80.0 + 0.05 * lap over 30 laps
        times = {"1": {lap: 80.0 + 0.05 * lap for lap in range(1, 31)}}
        meta = {"1": {"code": "VER", "stints": [{"compound": "MEDIUM", "laps": 30}]}}
        rows = backtest_deg.run_backtest(times, meta, freezes=(10, 20), total_laps=50)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["scored"], 1)
        self.assertLess(rows[0]["mae"], 0.05)


if __name__ == "__main__":
    unittest.main()
