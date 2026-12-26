#!/usr/bin/env python3
"""Generate a self-contained synthetic SQLite demo database.

Zero real telemetry, zero API keys, zero network calls. Useful for instant
local exploration (`./run.sh demo`) and reproducible screenshots.

Usage:
    .venv/bin/python tools/seed_demo.py --db /tmp/f1-agentic-demo/demo.db
"""
from __future__ import annotations

import argparse
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


# 12 synthetic drivers across 6 fictional teams.
# Colors are bare hex WITHOUT leading '#' because archive/live UIs prepend '#'.
DRIVERS = [
    ("1",  "ALX", "Alex Mercer",    "Apex Racing",      "e10600", 82.65, 1),
    ("4",  "KAI", "Kai Takahashi",  "Veloce GP",        "ff8000", 82.77, 2),
    ("16", "LEO", "Leo Moreau",     "Scuderia Nord",    "dc0000", 82.89, 3),
    ("63", "SAM", "Sam Brooks",     "Silverline F1",    "00d2be", 83.00, 4),
    ("14", "REN", "Ren Sato",       "Apex Racing",      "e10600", 83.11, 5),
    ("55", "MIA", "Mia Lind",       "Veloce GP",        "ff8000", 83.22, 6),
    ("81", "JON", "Jon Silva",      "Scuderia Nord",    "dc0000", 83.33, 7),
    ("10", "TOM", "Tom Novak",      "Silverline F1",    "00d2be", 83.44, 8),
    ("23", "EVA", "Eva Costa",      "Horizon Works",    "3671c6", 83.55, 9),
    ("27", "MAX", "Max Weber",      "Horizon Works",    "3671c6", 83.66, 10),
    ("18", "NOH", "Noah Park",      "Meridian GP",      "229971", 83.77, 11),
    ("44", "ZOE", "Zoe Meyer",      "Meridian GP",      "229971", 83.88, 12),
]

# 1-stop strategies spanning 40 laps: (compound1, pit_lap, compound2)
STRATEGIES = {
    "1":  ("SOFT",   14, "MEDIUM"),
    "4":  ("MEDIUM", 22, "HARD"),
    "16": ("SOFT",   15, "HARD"),
    "63": ("MEDIUM", 20, "SOFT"),
    "14": ("SOFT",   16, "MEDIUM"),
    "55": ("HARD",   24, "MEDIUM"),
    "81": ("MEDIUM", 21, "HARD"),
    "10": ("SOFT",   13, "HARD"),
    "23": ("MEDIUM", 19, "SOFT"),
    "27": ("SOFT",   17, "MEDIUM"),
    "18": ("HARD",   25, "SOFT"),
    "44": ("MEDIUM", 23, "HARD"),
}

# Raw lap-time slope per compound (fuel burn offsets ~ -0.08 s/lap on a 40-lap race).
# Resulting fuel-corrected degradation is positive and clearly ordered:
# SOFT > MEDIUM > HARD.
COMPOUND_OFFSET = {"SOFT": 0.0, "MEDIUM": 0.48, "HARD": 0.92}
COMPOUND_RAW_SLOPE = {"SOFT": 0.048, "MEDIUM": -0.008, "HARD": -0.040}


def _fmt_lap(sec: float) -> str:
    m = int(sec // 60)
    s = sec - m * 60
    return f"{m}:{s:06.3f}"


def _make_segs(rng: random.Random, best_like: bool = False) -> list[int]:
    if best_like:
        return [rng.choice([2048, 2049, 2048, 2051]) for _ in range(7)]
    return [rng.choice([2051, 2048, 2051, 2051, 2048]) for _ in range(7)]


def _seed_short_session(store, path: str, meeting: str, session: str, date: str,
                        rng: random.Random, laps_count: int = 8, offset: float = 0.0) -> int:
    rid = store.upsert_race(
        path,
        meeting=meeting,
        official=f"FORMULA 1 {meeting.upper()} 2026",
        session=session,
        year=2026,
        start_date=date,
        end_date=date,
        meeting_key=9901,
        source=store.SOURCE_LIVE,
    )
    lap_items = []
    sec_items = []
    best_by_drv: dict[str, float] = {}
    last_by_drv: dict[str, float] = {}
    bsec_by_drv: dict[str, list[float]] = {}
    for lap in range(1, laps_count + 1):
        for num, code, name, team, color, base, grid in DRIVERS:
            t = base + offset + rng.uniform(-0.35, 0.55)
            s1 = round(t * 0.31, 3)
            s2 = round(t * 0.40, 3)
            s3 = round(t - s1 - s2, 3)
            t = round(s1 + s2 + s3, 3)
            lap_items.append((num, lap, t))
            sec_items.append((num, lap, s1, s2, s3, _make_segs(rng), _make_segs(rng), _make_segs(rng)))
            last_by_drv[num] = t
            if num not in best_by_drv or t < best_by_drv[num]:
                best_by_drv[num] = t
                bsec_by_drv[num] = [s1, s2, s3]

    ordered = sorted(DRIVERS, key=lambda d: best_by_drv[d[0]])
    leader_best = best_by_drv[ordered[0][0]]
    fbest = [min(bsec_by_drv[d[0]][i] for d in DRIVERS) for i in range(3)]
    rows = []
    for pos, (num, code, name, team, color, base, grid) in enumerate(ordered, 1):
        b = best_by_drv[num]
        bs = bsec_by_drv[num]
        gap = "" if pos == 1 else f"+{b - leader_best:.3f}"
        st_flags = ["p" if abs(bs[i] - fbest[i]) < 1e-3 else "g" for i in range(3)]
        rows.append({
            "pos": pos, "num": num, "code": code, "name": name, "team": team,
            "color": color, "grid": grid, "gap": gap, "int": gap,
            "laps": laps_count, "last": _fmt_lap(last_by_drv[num]),
            "best": _fmt_lap(b), "pit": 1, "inpit": False,
            "tyre": "SOFT" if session == "Qualifying" else "MEDIUM",
            "tyre_age": 2 if session == "Qualifying" else 4,
            "s1": bs[0], "s2": bs[1], "s3": bs[2],
            "s_status": st_flags,
            "segs": [_make_segs(rng, True), _make_segs(rng, True), _make_segs(rng, True)],
        })

    snap = {
        "meeting": meeting,
        "official": f"FORMULA 1 {meeting.upper()} 2026",
        "session": session,
        "year": 2026,
        "lap": laps_count,
        "total_laps": None,
        "status": "Finalised",
        "weather": {"air": 23.4, "track": 34.1, "humidity": 46, "rain": 0, "wind": 2.4},
        "rows": rows,
        "rc": [{"ts": f"{date[:10]}T15:00:00Z", "cat": "Flag", "msg": "CHEQUERED FLAG"}],
    }
    store.put_lap_times(rid, lap_items)
    store.put_sectors(rid, sec_items, source=store.SOURCE_LIVE)
    store.put_frame(rid, laps_count, snap, source=store.SOURCE_LIVE, ts=f"{date[:10]}T15:00:00Z")
    store.update_race_state(rid, final_status="Finalised")
    return rid


def _seed_race(store, meeting: str, rng: random.Random, total_laps: int = 40) -> int:
    path = "2026/2026-09-06_Apex_Grand_Prix/2026-09-06_Race/"
    rid = store.upsert_race(
        path,
        meeting=meeting,
        official=f"FORMULA 1 {meeting.upper()} 2026",
        session="Race",
        year=2026,
        start_date="2026-09-06T13:00:00Z",
        end_date="2026-09-06T14:35:00Z",
        meeting_key=9901,
        source=store.SOURCE_LIVE,
    )

    cum_time = {d[0]: (d[6] - 1) * 0.42 for d in DRIVERS}
    best_lap = {}
    best_sec = {}
    pit_count = {d[0]: 0 for d in DRIVERS}
    all_lap_items = []
    all_sec_items = []

    for lap in range(1, total_laps + 1):
        fuel_effect = -0.055 * (lap - 1)
        last_lap = {}
        last_sec = {}
        tyre_now = {}
        age_now = {}
        inpit_now = {}

        for num, code, name, team, color, base, grid in DRIVERS:
            c1, pit_lap, c2 = STRATEGIES[num]
            if lap <= pit_lap:
                comp, age = c1, lap
            else:
                comp, age = c2, lap - pit_lap
            is_pit = (lap == pit_lap)
            if is_pit:
                pit_count[num] += 1

            noise = rng.uniform(-0.14, 0.14)
            # Subtle pace differentiation so gap lines cross nicely around pit stops.
            t = (base + COMPOUND_OFFSET[comp]
                 + fuel_effect
                 + (COMPOUND_RAW_SLOPE[comp] + 0.055) * (age - 1)
                 + noise)
            if lap == 1:
                t += 2.6 + (grid - 1) * 0.18
            if is_pit:
                t += 21.8

            s1 = round(t * 0.312, 3)
            s2 = round(t * 0.398, 3)
            s3 = round(t - s1 - s2, 3)
            t = round(s1 + s2 + s3, 3)

            cum_time[num] += t
            last_lap[num] = t
            last_sec[num] = (s1, s2, s3)
            tyre_now[num] = comp
            age_now[num] = age
            inpit_now[num] = is_pit

            all_lap_items.append((num, lap, t))
            segs = [_make_segs(rng, lap == 28 and num == "1") for _ in range(3)]
            all_sec_items.append((num, lap, s1, s2, s3, segs[0], segs[1], segs[2]))

            if not is_pit and (num not in best_lap or t < best_lap[num]):
                best_lap[num] = t
                best_sec[num] = [s1, s2, s3]

        ordered = sorted(DRIVERS, key=lambda d: cum_time[d[0]])
        lead_t = cum_time[ordered[0][0]]
        fbest = [
            min(best_sec[d[0]][i] for d in DRIVERS if d[0] in best_sec)
            for i in range(3)
        ]

        rows = []
        prev_t = lead_t
        for pos, (num, code, name, team, color, base, grid) in enumerate(ordered, 1):
            ct = cum_time[num]
            gap = "" if pos == 1 else f"+{ct - lead_t:.3f}"
            interval = "" if pos == 1 else f"+{ct - prev_t:.3f}"
            prev_t = ct
            s1, s2, s3 = last_sec[num]
            bs = best_sec.get(num, [s1, s2, s3])
            st_flags = [
                "p" if abs(val - fbest[i]) < 0.04 else ("g" if val <= bs[i] + 0.06 else "y")
                for i, val in enumerate((s1, s2, s3))
            ]
            ideal = round(sum(bs), 3)
            loss = round(last_lap[num] - ideal, 3) if not inpit_now[num] else None
            rows.append({
                "pos": pos,
                "num": num,
                "code": code,
                "name": name,
                "team": team,
                "color": color,
                "grid": grid,
                "gap": gap,
                "int": interval,
                "laps": lap,
                "last": _fmt_lap(last_lap[num]),
                "best": _fmt_lap(best_lap.get(num, last_lap[num])),
                "pit": pit_count[num],
                "inpit": inpit_now[num],
                "tyre": tyre_now[num],
                "tyre_age": age_now[num],
                "s1": s1,
                "s2": s2,
                "s3": s3,
                "bs1": bs[0],
                "bs2": bs[1],
                "bs3": bs[2],
                "s_status": st_flags,
                "ideal": ideal,
                "loss": loss,
                "segs": [_make_segs(rng, s == "p") for s in st_flags],
                "b_segs": [_make_segs(rng, True) for _ in range(3)],
            })

        rc = [{"ts": f"2026-09-06T13:{min(59, lap):02d}:00Z", "cat": "Flag", "msg": "GREEN LIGHT - TRACK CLEAR"}]
        if lap == 14:
            rc.append({"ts": "2026-09-06T13:14:22Z", "cat": "Pit", "msg": "CAR 1 (ALX) PITS — SOFT -> MEDIUM"})
        if lap == total_laps:
            rc.append({"ts": "2026-09-06T14:02:10Z", "cat": "Flag", "msg": "CHEQUERED FLAG"})

        snap = {
            "meeting": meeting,
            "official": f"FORMULA 1 {meeting.upper()} 2026",
            "session": "Race",
            "year": 2026,
            "lap": lap,
            "total_laps": total_laps,
            "status": "Finalised" if lap == total_laps else "Started",
            "weather": {"air": 24.8, "track": 37.6, "humidity": 42, "rain": 0, "wind": 3.1},
            "rows": rows,
            "rc": rc,
        }
        ts = f"2026-09-06T{13 + (lap * 90) // 3600:02d}:{((lap * 90) % 3600) // 60:02d}:00Z"
        store.put_frame(rid, lap, snap, source=store.SOURCE_LIVE, ts=ts)

    store.put_lap_times(rid, all_lap_items)
    store.put_sectors(rid, all_sec_items, source=store.SOURCE_LIVE)
    store.update_race_state(rid, total_laps=total_laps, final_status="Finalised")
    return rid


def _seed_standings(store) -> None:
    d_rows = []
    team_pts: dict[str, dict] = {}
    pts_table = [214, 198, 176, 152, 134, 118, 96, 82, 54, 41, 28, 19]
    wins_table = [5, 3, 2, 1, 1, 0, 0, 0, 0, 0, 0, 0]
    for idx, (num, code, name, team, color, _, _) in enumerate(DRIVERS):
        tid = team.lower().replace(" ", "_")
        d_rows.append({
            "key": code, "position": idx + 1, "points": pts_table[idx],
            "wins": wins_table[idx], "code": code, "name": name,
            "team": team, "team_id": tid, "number": num, "nationality": "INT",
        })
        t = team_pts.setdefault(tid, {"key": tid, "name": team, "points": 0, "wins": 0, "nationality": "INT"})
        t["points"] += pts_table[idx]
        t["wins"] += wins_table[idx]

    c_rows = sorted(team_pts.values(), key=lambda x: (-x["points"], -x["wins"]))
    for pos, row in enumerate(c_rows, 1):
        row["position"] = pos

    store.put_standings(2026, store.STANDING_KIND_DRIVER, d_rows, round_no=12,
                        source="synthetic-demo", url="local://demo")
    store.put_standings(2026, store.STANDING_KIND_CONSTRUCTOR, c_rows, round_no=12,
                        source="synthetic-demo", url="local://demo")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Seed a synthetic F1 Agentic Analyst demo SQLite database.")
    ap.add_argument("--db", default="/tmp/f1-agentic-demo/demo.db",
                    help="Target SQLite path (default: /tmp/f1-agentic-demo/demo.db)")
    args = ap.parse_args(argv)

    db_path = Path(args.db).expanduser().resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        for suf in ("", "-wal", "-shm"):
            p = Path(str(db_path) + suf)
            if p.exists():
                p.unlink()

    os.environ["F1_DASH_DB"] = str(db_path)
    sys.path.insert(0, str(ROOT))
    import store  # noqa: E402

    store.init_db()
    rng = random.Random(42)
    meeting = "Apex Grand Prix"
    _seed_short_session(store, "2026/2026-09-04_Apex_Grand_Prix/2026-09-04_Practice_1/", meeting, "Practice 1", "2026-09-04T11:30:00Z", rng, 6, 1.4)
    _seed_short_session(store, "2026/2026-09-04_Apex_Grand_Prix/2026-09-04_Practice_2/", meeting, "Practice 2", "2026-09-04T15:00:00Z", rng, 8, 0.8)
    _seed_short_session(store, "2026/2026-09-05_Apex_Grand_Prix/2026-09-05_Practice_3/", meeting, "Practice 3", "2026-09-05T10:30:00Z", rng, 6, 0.4)
    _seed_short_session(store, "2026/2026-09-05_Apex_Grand_Prix/2026-09-05_Qualifying/", meeting, "Qualifying", "2026-09-05T14:00:00Z", rng, 8, -0.9)
    race_id = _seed_race(store, meeting, rng, total_laps=40)
    _seed_standings(store)

    print(f"Seeded synthetic demo DB: {db_path} (5 sessions, race_id={race_id}, 40 laps, 12 drivers)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
