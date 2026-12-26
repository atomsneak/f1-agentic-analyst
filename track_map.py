#!/usr/bin/env python3
"""Normalized circuit outlines, sector flag state, and estimated car positions.

Pure Python stdlib only. Circuit shapes are stylized, normalized closed-loop
polylines (0..1000 x 0..600) used strictly for visual orientation -- live GPS
coordinates are not present in the public unauthenticated feed, so positions are
honestly labelled as estimated from gaps / completed mini-sectors.
"""
from __future__ import annotations

import math
import re
from typing import Any

import stint_analytics

#: Closed-loop normalized circuit shapes (0..1000 x 0..600).
_CIRCUITS: list[tuple[tuple[str, ...], str, list[list[float]]]] = [
    (("monza", "italian"), "Monza", [
        [160, 470], [610, 470], [720, 455], [760, 415], [735, 360], [650, 310],
        [635, 250], [705, 195], [840, 155], [880, 115], [820, 95], [640, 115],
        [430, 145], [270, 185], [140, 260], [105, 355], [120, 440],
    ]),
    (("abu dhabi", "yas marina"), "Yas Marina", [
        [190, 460], [520, 460], [640, 430], [760, 470], [880, 410], [860, 270],
        [770, 200], [690, 240], [590, 175], [420, 130], [230, 140], [120, 230],
        [150, 350], [130, 425],
    ]),
    (("silverstone", "british"), "Silverstone", [
        [240, 460], [520, 470], [690, 430], [820, 330], [850, 210], [740, 130],
        [560, 120], [420, 165], [300, 140], [160, 185], [115, 290], [175, 390],
    ]),
    (("monaco",), "Monaco", [
        [180, 450], [420, 465], [620, 440], [780, 360], [860, 250], [780, 140],
        [640, 125], [560, 205], [460, 175], [320, 200], [220, 275], [140, 370],
    ]),
    (("spa", "belgian"), "Spa-Francorchamps", [
        [170, 430], [310, 475], [440, 420], [540, 290], [710, 180], [875, 135],
        [890, 250], [780, 360], [640, 390], [480, 475], [300, 505], [145, 485],
    ]),
    (("suzuka", "japanese"), "Suzuka", [
        [125, 360], [260, 430], [440, 350], [560, 240], [730, 160], [870, 210],
        [855, 335], [700, 380], [540, 310], [410, 210], [230, 170], [110, 250],
    ]),
    (("interlagos", "sao paulo", "são paulo", "brazil"), "Interlagos", [
        [200, 450], [490, 475], [730, 420], [855, 300], [790, 170], [620, 155],
        [490, 250], [370, 195], [220, 245], [140, 345],
    ]),
    (("austin", "united states", "cota"), "COTA", [
        [150, 460], [480, 470], [730, 430], [870, 310], [760, 215], [640, 250],
        [540, 155], [400, 120], [260, 185], [190, 290], [115, 390],
    ]),
    (("mexico",), "Mexico City", [
        [160, 465], [610, 465], [820, 430], [875, 320], [800, 200], [650, 160],
        [480, 190], [340, 145], [190, 180], [135, 300], [120, 415],
    ]),
    (("bahrain", "sakhir"), "Bahrain", [
        [160, 455], [600, 455], [790, 420], [860, 295], [730, 170], [580, 205],
        [480, 130], [320, 145], [200, 240], [120, 360],
    ]),
    (("jeddah", "saudi"), "Jeddah", [
        [110, 340], [240, 410], [400, 360], [550, 310], [720, 230], [885, 165],
        [895, 235], [760, 340], [580, 420], [380, 465], [190, 460],
    ]),
    (("melbourne", "australia", "albert park"), "Albert Park", [
        [170, 445], [480, 465], [720, 435], [855, 330], [810, 195], [640, 145],
        [470, 175], [320, 150], [175, 225], [125, 340],
    ]),
    (("barcelona", "spain", "spanish", "catalunya"), "Barcelona", [
        [165, 455], [600, 455], [790, 405], [860, 275], [720, 155], [520, 145],
        [360, 215], [220, 190], [130, 295], [120, 400],
    ]),
    (("imola", "emilia"), "Imola", [
        [140, 420], [420, 455], [660, 420], [840, 325], [865, 200], [700, 135],
        [520, 180], [350, 155], [180, 210], [115, 320],
    ]),
    (("canada", "montreal", "villeneuve"), "Montreal", [
        [135, 355], [340, 440], [600, 455], [835, 370], [875, 265], [740, 175],
        [520, 165], [310, 205], [140, 270],
    ]),
    (("austria", "red bull ring", "spielberg"), "Red Bull Ring", [
        [185, 455], [640, 455], [840, 345], [790, 165], [550, 135], [360, 215],
        [180, 270], [125, 385],
    ]),
    (("hungary", "hungarian", "hungaroring"), "Hungaroring", [
        [155, 450], [560, 465], [780, 415], [860, 290], [760, 175], [590, 190],
        [450, 135], [270, 185], [160, 295], [125, 395],
    ]),
    (("zandvoort", "dutch", "netherlands"), "Zandvoort", [
        [155, 450], [520, 470], [760, 415], [860, 290], [760, 160], [560, 145],
        [400, 230], [260, 180], [135, 285],
    ]),
    (("baku", "azerbaijan"), "Baku", [
        [130, 455], [640, 460], [860, 440], [865, 265], [730, 195], [580, 210],
        [450, 145], [280, 145], [165, 240], [125, 355],
    ]),
    (("singapore", "marina bay"), "Marina Bay", [
        [145, 435], [460, 470], [720, 440], [865, 330], [835, 190], [670, 140],
        [490, 190], [330, 150], [165, 225], [120, 340],
    ]),
    (("las vegas", "vegas"), "Las Vegas", [
        [140, 450], [620, 460], [865, 415], [880, 250], [700, 135], [460, 135],
        [240, 180], [130, 290], [115, 400],
    ]),
    (("qatar", "lusail"), "Lusail", [
        [165, 455], [580, 465], [800, 405], [865, 265], [730, 145], [520, 155],
        [340, 210], [175, 245], [125, 360],
    ]),
    (("miami",), "Miami", [
        [135, 455], [560, 465], [830, 420], [875, 290], [760, 175], [580, 160],
        [420, 225], [260, 175], [140, 285],
    ]),
    (("china", "shanghai", "chinese"), "Shanghai", [
        [150, 460], [590, 465], [820, 425], [875, 285], [730, 155], [560, 175],
        [430, 255], [300, 165], [165, 220], [120, 350],
    ]),
]

_GENERIC = [
    [180, 450], [560, 470], [810, 410], [870, 275], [760, 150],
    [520, 135], [300, 170], [140, 270], [120, 390],
]

_RC_YELLOW = re.compile(r"YELLOW\s+IN\s+TRACK\s+SECTOR\s+(\d+)", re.I)
_RC_CLEAR = re.compile(r"CLEAR\s+IN\s+TRACK\s+SECTOR\s+(\d+)", re.I)


def circuit_outline(meeting: str) -> dict[str, Any]:
    """Return normalized closed-loop circuit polyline for a meeting name."""
    low = (meeting or "").strip().lower()
    for keys, name, pts in _CIRCUITS:
        if any(k in low for k in keys):
            return {"name": name, "matched": True, "points": pts, "sectors": [0.0, 0.33, 0.66, 1.0]}
    return {"name": meeting or "Circuit", "matched": False, "points": _GENERIC, "sectors": [0.0, 0.33, 0.66, 1.0]}


def point_at(points: list[list[float]], progress: float) -> tuple[float, float]:
    """Interpolate (x, y) linearly along a closed polyline for progress in [0, 1)."""
    if not points:
        return 500.0, 300.0
    if len(points) == 1:
        return float(points[0][0]), float(points[0][1])
    p = float(progress) % 1.0
    segs: list[float] = []
    total = 0.0
    n = len(points)
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        d = math.hypot(x2 - x1, y2 - y1)
        segs.append(d)
        total += d
    if total <= 0:
        return float(points[0][0]), float(points[0][1])
    target = p * total
    acc = 0.0
    for i, d in enumerate(segs):
        if acc + d >= target or i == n - 1:
            t = (target - acc) / d if d > 0 else 0.0
            x1, y1 = points[i]
            x2, y2 = points[(i + 1) % n]
            return round(x1 + (x2 - x1) * t, 1), round(y1 + (y2 - y1) * t, 1)
        acc += d
    return float(points[0][0]), float(points[0][1])


def sector_flags(snap: dict) -> dict[str, str]:
    """Infer S1/S2/S3 flag colours from TrackStatus and recent RaceControlMessages."""
    track = str(snap.get("track") or "").lower()
    if "red" in track:
        return {"s1": "red", "s2": "red", "s3": "red"}
    if any(k in track for k in ("sc", "vsc", "yellow", "safety")):
        return {"s1": "yellow", "s2": "yellow", "s3": "yellow"}
    flags = {"s1": "green", "s2": "green", "s3": "green"}
    for m in (snap.get("rc") or [])[-30:]:
        msg = str(m.get("msg") or "")
        ym = _RC_YELLOW.search(msg)
        if ym:
            sec_num = int(ym.group(1))
            idx = 1 if sec_num <= 6 else (2 if sec_num <= 12 else 3)
            flags[f"s{idx}"] = "yellow"
            continue
        cm = _RC_CLEAR.search(msg)
        if cm:
            sec_num = int(cm.group(1))
            idx = 1 if sec_num <= 6 else (2 if sec_num <= 12 else 3)
            flags[f"s{idx}"] = "green"
    return flags


def _leader_progress(rows: list[dict]) -> float:
    for r in rows:
        segs = r.get("segs")
        if isinstance(segs, list) and segs:
            flat = [x for sub in segs for x in (sub if isinstance(sub, list) else [sub])]
            if flat:
                done = sum(1 for x in flat if isinstance(x, (int, float)) and x > 0)
                if done:
                    return (done / len(flat)) % 1.0
    return 0.12


def estimate_positions(snap: dict) -> dict[str, Any]:
    """Estimate normalized car positions around the circuit from gaps/mini-sectors."""
    outline = circuit_outline(snap.get("meeting") or "")
    rows = [r for r in (snap.get("rows") or []) if r.get("code") and not r.get("retired")]
    bests = [float(r["best"]) for r in rows if isinstance(r.get("best"), (int, float)) and r["best"] > 0]
    ref_lap = min(bests) if bests else 85.0
    base_prog = _leader_progress(rows)

    cars: list[dict[str, Any]] = []
    n_rows = max(1, len(rows))
    for idx, r in enumerate(rows):
        g = stint_analytics.parse_gap_sec(r.get("gap"))
        if g is not None:
            prog = (base_prog - (g % ref_lap) / ref_lap) % 1.0
        else:
            prog = (base_prog - (idx / n_rows) * 0.92) % 1.0
        x, y = point_at(outline["points"], prog)
        col = str(r.get("color") or "888888").lstrip("#")
        cars.append({
            "code": str(r["code"]),
            "pos": int(r.get("pos") or idx + 1),
            "color": f"#{col}",
            "x": x,
            "y": y,
            "progress": round(prog, 4),
            "inpit": bool(r.get("inpit")),
            "gap": r.get("gap") or "",
        })
    return {
        "circuit": outline,
        "flags": sector_flags(snap),
        "source": "estimated",
        "cars": cars,
    }
