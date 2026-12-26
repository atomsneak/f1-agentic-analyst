#!/usr/bin/env python3
"""Unit tests for normalized track map outlines, sector flags, and position estimates."""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import track_map as tm  # noqa: E402


class TrackMapTest(unittest.TestCase):
    def test_known_and_generic_circuit_matching(self):
        ad = tm.circuit_outline("Abu Dhabi Grand Prix")
        self.assertTrue(ad["matched"])
        self.assertEqual(ad["name"], "Yas Marina")
        mz = tm.circuit_outline("Italian Grand Prix Monza")
        self.assertTrue(mz["matched"])
        self.assertEqual(mz["name"], "Monza")
        fb = tm.circuit_outline("Unknown Future GP")
        self.assertFalse(fb["matched"])
        self.assertGreaterEqual(len(fb["points"]), 5)

    def test_point_at_wraps_and_stays_in_bounds(self):
        pts = [[0, 0], [100, 0], [100, 100], [0, 100]]
        x0, y0 = tm.point_at(pts, 0.0)
        x1, y1 = tm.point_at(pts, 1.0)
        self.assertEqual((x0, y0), (x1, y1))
        xm, ym = tm.point_at(pts, 0.5)
        self.assertAlmostEqual(xm, 100.0, places=1)
        self.assertAlmostEqual(ym, 100.0, places=1)

    def test_sector_flags_track_status_and_rc(self):
        self.assertEqual(tm.sector_flags({"track": "Red"})["s1"], "red")
        self.assertEqual(tm.sector_flags({"track": "SCDeployed"})["s2"], "yellow")
        rc_y = tm.sector_flags({"track": "AllClear", "rc": [
            {"msg": "YELLOW IN TRACK SECTOR 3"},
        ]})
        self.assertEqual(rc_y, {"s1": "yellow", "s2": "green", "s3": "green"})
        rc_c = tm.sector_flags({"track": "AllClear", "rc": [
            {"msg": "YELLOW IN TRACK SECTOR 3"},
            {"msg": "CLEAR IN TRACK SECTOR 3"},
        ]})
        self.assertEqual(rc_c, {"s1": "green", "s2": "green", "s3": "green"})

    def test_estimate_positions_produces_valid_cars(self):
        snap = {
            "meeting": "Monza GP",
            "track": "AllClear",
            "rows": [
                {"code": "VER", "pos": 1, "gap": "LEADER", "best": 80.0, "color": "3671C6", "inpit": False},
                {"code": "NOR", "pos": 2, "gap": "+10.000", "best": 80.2, "color": "FF8000", "inpit": False},
                {"code": "LEC", "pos": 3, "gap": "+25.000", "best": 80.5, "color": "E80020", "inpit": True},
                {"code": "OUT", "pos": 4, "gap": "", "retired": True},
            ],
        }
        est = tm.estimate_positions(snap)
        self.assertEqual(est["source"], "estimated")
        self.assertEqual(len(est["cars"]), 3)
        self.assertTrue(any(c["code"] == "LEC" and c["inpit"] for c in est["cars"]))
        for c in est["cars"]:
            self.assertGreaterEqual(c["x"], 0)
            self.assertLessEqual(c["x"], 1000)


if __name__ == "__main__":
    unittest.main()
