#!/usr/bin/env python3
"""Frozen-clock backtest for stint_analytics tyre-degradation predictions.

Read-only CLI: slices stored lap times strictly to `lap <= F` at each freeze
point (zero lookahead), fits Theil-Sen raw slopes, projects the remaining clean
laps of active stints, and prints MAE / bias / scored stint counts.

Usage:
  .venv/bin/python tools/backtest_deg.py
  .venv/bin/python tools/backtest_deg.py --race-id 115 --freezes 20,30,40
"""
from __future__ import annotations

import argparse
import os
import statistics
import sys
from typing import Any

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import stint_analytics as sa  # noqa: E402
import store  # noqa: E402


def run_backtest(times: dict[str, dict[int, float]],
                 driver_meta: dict[str, dict],
                 *, freezes: tuple[int, ...] = (20, 30, 40),
                 total_laps: int | None = None,
                 min_post_laps: int = 3) -> list[dict[str, Any]]:
    """Score freeze-point degradation projections strictly on post-freeze clean laps."""
    results: list[dict[str, Any]] = []
    for f_lap in freezes:
        trunc = {num: {l: s for l, s in hist.items() if l <= f_lap}
                 for num, hist in (times or {}).items()}
        fit = sa.stint_degradation(trunc, driver_meta, total_laps=total_laps)
        errors: list[float] = []
        abs_errors: list[float] = []
        for st in fit["stints"]:
            num = st["num"]
            full_hist = times.get(num) or {}
            # Find true end of this stint from full history/metadata (scoring only!).
            spans = sa._stint_spans((driver_meta.get(num) or {}).get("stints"),
                                    max(full_hist) if full_hist else st["end"])
            match = [sp for sp in spans if sp[1] == st["start"] and sp[0] == st["compound"]]
            true_end = match[0][2] if match else st["end"]
            post_raw = [(l, full_hist[l]) for l in range(f_lap + 1, true_end + 1) if l in full_hist]
            post_clean = sa.clean_stint_laps(post_raw)
            if len(post_clean) < min_post_laps:
                continue
            pre_raw = [(l, full_hist[l]) for l in range(st["start"], f_lap + 1) if l in full_hist]
            pre_clean = sa.clean_stint_laps(pre_raw)
            if not pre_clean:
                continue
            anchor_lap = pre_clean[-1][0]
            anchor_sec = pre_clean[-1][1]
            slope = st["raw_slope"]
            pred_avg = statistics.mean(anchor_sec + slope * (l - anchor_lap) for l, _ in post_clean)
            real_avg = statistics.mean(s for _, s in post_clean)
            err = pred_avg - real_avg
            errors.append(err)
            abs_errors.append(abs(err))

        results.append({
            "freeze": int(f_lap),
            "scored": len(errors),
            "mae": round(statistics.mean(abs_errors), 3) if abs_errors else None,
            "bias": round(statistics.mean(errors), 3) if errors else None,
        })
    return results


def _pick_race(race_id: int | None) -> dict | None:
    races = store.list_races()
    if race_id is not None:
        return next((r for r in races if int(r["id"]) == int(race_id)), None)
    cand = [r for r in races if (r.get("session") or "").lower() == "race" and (r.get("n_frames") or 0) >= 20]
    if not cand:
        return races[0] if races else None
    cand.sort(key=lambda r: (r.get("n_frames") or 0, r.get("id") or 0), reverse=True)
    return cand[0]


def main() -> int:
    ap = argparse.ArgumentParser(description="Frozen-clock backtest for stint_analytics")
    ap.add_argument("--race-id", type=int, default=None, help="Archive race id (default: richest Race)")
    ap.add_argument("--freezes", default="20,30,40", help="Comma-separated freeze laps (default: 20,30,40)")
    args = ap.parse_args()

    race = _pick_race(args.race_id)
    if not race:
        print("Arşivde yarış bulunamadı.", file=sys.stderr)
        return 1
    freezes = tuple(int(x.strip()) for x in args.freezes.split(",") if x.strip().isdigit())
    rid = int(race["id"])
    times = store.all_lap_times(rid)
    meta = store.race_driver_meta(rid)
    rows = run_backtest(times, meta, freezes=freezes, total_laps=race.get("total_laps"))

    print(f"Backtest: #{rid} {race.get('meeting')} {race.get('year')} ({race.get('session')})")
    print(f"{'Freeze':>8} | {'Stints':>6} | {'MAE (s)':>8} | {'Bias (s)':>9}")
    print("-" * 40)
    for r in rows:
        mae = f"{r['mae']:.3f}" if r["mae"] is not None else "—"
        bias = f"{r['bias']:+.3f}" if r["bias"] is not None else "—"
        print(f"Lap {r['freeze']:<4} | {r['scored']:>6} | {mae:>8} | {bias:>9}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
