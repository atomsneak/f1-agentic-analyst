#!/usr/bin/env python3
"""Deterministic tyre degradation (fuel-corrected Theil-Sen) & pit-window rejoin.

Pure Python stdlib only -- zero pandas/scipy dependencies. Every number is computed
here with explicit assumptions and confidence labels so the LLM briefing quotes
measured values instead of inventing slopes or pit-rejoin positions.
"""
from __future__ import annotations

import re
import statistics
from typing import Any

import points
import store

#: Typical F1 fuel-burn pace improvement (~3.2 s across a full race distance).
#: Used as an explicit reference when computing fuel-corrected tyre degradation.
DEFAULT_FUEL_SLOPE = -0.055  # s/lap (negative = faster as car gets lighter)
DEFAULT_PIT_LOSS = 22.0      # s green-flag pit lane time loss

MIN_CLEAN_LAPS = 4           # fewer clean laps -> skip slope, never invent
SOLID_CLEAN_LAPS = 8         # 4..7 -> provisional, 8+ -> solid
OUTLIER_LOW_RATIO = 0.80
OUTLIER_HIGH_RATIO = 1.07
OUTLAP_RATIO = 1.02

_GAP_NUM = re.compile(r"^[+]?\d+(?:\.\d+)?$")


def theil_sen_slope(pts: list[tuple[int, float]]) -> float | None:
    """Robust median pairwise slope (seconds per lap) for sorted (lap, sec) pairs."""
    if len(pts) < 2:
        return None
    slopes: list[float] = []
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        for j in range(i + 1, n):
            x2, y2 = pts[j]
            if x2 > x1:
                slopes.append((y2 - y1) / (x2 - x1))
    return statistics.median(slopes) if slopes else None


def clean_stint_laps(pairs: list[tuple[int, float]]) -> list[tuple[int, float]]:
    """Filter pit/SC/VSC/traffic outliers and obvious out-lap warmup from one stint."""
    valid = sorted((int(lap), float(sec)) for lap, sec in pairs
                   if isinstance(sec, (int, float)) and sec > 0)
    if len(valid) < 3:
        return valid
    med = statistics.median(s for _, s in valid)
    lo, hi = med * OUTLIER_LOW_RATIO, med * OUTLIER_HIGH_RATIO
    cleaned = [(lap, s) for lap, s in valid if lo <= s <= hi]
    if len(cleaned) >= 3 and cleaned[0][1] > med * OUTLAP_RATIO:
        cleaned = cleaned[1:]
    return cleaned


def estimate_fuel_slope(*, total_laps: int | None = None) -> tuple[float, str]:
    """Reference fuel-burn slope (s/lap, negative = faster)."""
    if isinstance(total_laps, int) and total_laps >= 20:
        slope = max(-0.080, min(-0.035, -3.2 / float(total_laps)))
        return round(slope, 4), f"fizik referansı ({total_laps} tur)"
    return DEFAULT_FUEL_SLOPE, "fizik referansı (varsayılan)"


def _stint_spans(stints: list[dict] | None, last_lap: int) -> list[tuple[str, int, int]]:
    """[(compound, start_lap, end_lap)] from either start/end or laps-count stints."""
    if not stints:
        return []
    spans: list[tuple[str, int, int]] = []
    # Support archive.py shape ({compound, start, end, laps}) as well as store shape ({compound, laps}).
    if all(isinstance(s.get("start"), int) and isinstance(s.get("end"), int) for s in stints if s):
        for st in stints:
            if not st:
                continue
            comp = (st.get("compound") or "?").upper()
            a, b = int(st["start"]), min(int(st["end"]), last_lap)
            if b >= a:
                spans.append((comp, a, b))
        return spans

    lap = 1
    for st in stints:
        n = st.get("laps") if isinstance(st, dict) else None
        if not isinstance(n, int) or n <= 0:
            continue
        comp = (st.get("compound") or "?").upper()
        spans.append((comp, lap, min(lap + n - 1, last_lap)))
        lap += n
        if lap > last_lap:
            break
    if lap <= last_lap:
        spans.append(("?", lap, last_lap))
    return spans


def stint_degradation(times: dict[str, dict[int, float]],
                      driver_meta: dict[str, dict],
                      *, total_laps: int | None = None) -> dict[str, Any]:
    """Compute fuel-corrected Theil-Sen tyre degradation per stint and compound."""
    fuel_slope, fuel_source = estimate_fuel_slope(total_laps=total_laps)
    stints_out: list[dict[str, Any]] = []
    by_compound: dict[str, list[dict[str, Any]]] = {}

    for num, hist in (times or {}).items():
        if not hist:
            continue
        meta = (driver_meta or {}).get(str(num)) or {}
        code = meta.get("code") or str(num)
        last_lap = max(hist)
        spans = _stint_spans(meta.get("stints"), last_lap)
        if not spans:
            continue
        for comp, a, b in spans:
            if comp == "?":
                continue
            raw_pairs = [(lap, hist[lap]) for lap in range(a, b + 1) if lap in hist]
            cleaned = clean_stint_laps(raw_pairs)
            if len(cleaned) < MIN_CLEAN_LAPS:
                continue
            raw_slope = theil_sen_slope(cleaned)
            if raw_slope is None:
                continue
            deg = raw_slope - fuel_slope
            conf = "solid" if len(cleaned) >= SOLID_CLEAN_LAPS else "provisional"
            rec = {
                "num": str(num),
                "code": code,
                "compound": comp,
                "start": a,
                "end": b,
                "clean_laps": len(cleaned),
                "raw_slope": round(raw_slope, 4),
                "deg": round(deg, 4),
                "median_pace": round(statistics.median(s for _, s in cleaned), 3),
                "confidence": conf,
            }
            stints_out.append(rec)
            by_compound.setdefault(comp, []).append(rec)

    compounds: dict[str, dict[str, Any]] = {}
    for comp in ("SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"):
        rows = by_compound.get(comp)
        if not rows:
            continue
        compounds[comp] = {
            "median_deg": round(statistics.median(r["deg"] for r in rows), 4),
            "stints": len(rows),
            "solid_stints": sum(1 for r in rows if r["confidence"] == "solid"),
        }
    for comp, rows in sorted(by_compound.items()):
        if comp in compounds:
            continue
        compounds[comp] = {
            "median_deg": round(statistics.median(r["deg"] for r in rows), 4),
            "stints": len(rows),
            "solid_stints": sum(1 for r in rows if r["confidence"] == "solid"),
        }

    return {
        "fuel_slope": fuel_slope,
        "fuel_source": fuel_source,
        "compounds": compounds,
        "stints": stints_out,
    }


def parse_gap_sec(gap: Any) -> float | None:
    """Parse gap-to-leader string ('LEADER', '+12.345', '4.2') into seconds; None for lapped."""
    if gap is None:
        return None
    if isinstance(gap, (int, float)):
        return float(gap)
    s = str(gap).strip().upper()
    if not s or s == "LEADER":
        return 0.0
    if "LAP" in s or s.endswith("L"):
        return None
    if _GAP_NUM.match(s):
        return float(s.lstrip("+"))
    return None


def pit_window_rejoin(rows: list[dict], *, pit_loss: float = DEFAULT_PIT_LOSS,
                      limit: int = 10) -> list[dict[str, Any]]:
    """Estimate where top drivers would rejoin after a green-flag pit stop."""
    field: list[tuple[int, str, float]] = []
    for r in rows or []:
        code = r.get("code")
        pos = r.get("pos")
        g = parse_gap_sec(r.get("gap"))
        if not code or pos is None or g is None:
            continue
        field.append((int(pos), str(code), g))
    if len(field) < 3:
        return []
    field.sort(key=lambda x: (x[2], x[0]))

    out: list[dict[str, Any]] = []
    for pos, code, gap in field[:limit]:
        rejoin_gap = gap + pit_loss
        others = [(p, c, g) for p, c, g in field if c != code]
        ahead = [o for o in others if o[2] <= rejoin_gap]
        behind = [o for o in others if o[2] > rejoin_gap]
        rejoin_pos = len(ahead) + 1
        a_car = ahead[-1] if ahead else None
        b_car = behind[0] if behind else None
        out.append({
            "code": code,
            "pos": pos,
            "gap": round(gap, 3),
            "rejoin_pos": rejoin_pos,
            "ahead_code": a_car[1] if a_car else None,
            "ahead_gap": round(rejoin_gap - a_car[2], 1) if a_car else None,
            "behind_code": b_car[1] if b_car else None,
            "behind_gap": round(b_car[2] - rejoin_gap, 1) if b_car else None,
        })
    return out


def degradation_block(rid: int, *, total_laps: int | None = None,
                      max_drivers: int = 10) -> str:
    """Compact deterministic tyre-degradation block for the LLM briefing."""
    times = store.all_lap_times(rid)
    if not times:
        return ""
    meta = store.race_driver_meta(rid)
    res = stint_degradation(times, meta, total_laps=total_laps)
    if not res["stints"]:
        return ""

    comp_parts = [
        f"{c} {d['median_deg']:+.3f} sn/tur ({d['stints']} stint)"
        for c, d in res["compounds"].items()
    ]
    # Keep latest valid stint per driver, sorted by final lap desc / clean laps desc.
    by_drv: dict[str, dict[str, Any]] = {}
    for st in res["stints"]:
        prev = by_drv.get(st["code"])
        if prev is None or st["end"] >= prev["end"]:
            by_drv[st["code"]] = st
    picked = sorted(by_drv.values(), key=lambda x: (-x["clean_laps"], x["median_pace"]))[:max_drivers]
    drv_parts = [
        f"{s['code']} {s['compound']}({s['start']}-{s['end']}): {s['deg']:+.3f} sn/tur"
        + ("*" if s["confidence"] == "provisional" else "")
        for s in picked
    ]
    head = (
        f"LASTİK AŞINMASI — yakıt düzeltmeli Theil-Sen eğimi "
        f"(yakıt: {res['fuel_slope']:+.3f} sn/tur, {res['fuel_source']}; "
        f"pozitif=aşınma, *ön-tahmin <{SOLID_CLEAN_LAPS} temiz tur):"
    )
    lines = [head, "  Bileşik medyanı: " + " · ".join(comp_parts)]
    if drv_parts:
        lines.append("  Son stintler: " + " · ".join(drv_parts))
    return "\n".join(lines)


def pit_window_block(snap: dict, *, pit_loss: float = DEFAULT_PIT_LOSS) -> str:
    """Compact deterministic pit-window rejoin projection for race/sprint briefings."""
    stype = snap.get("session_type") or points.session_type(snap.get("session"))
    if not stype.get("has_race_distance"):
        return ""
    rejoins = pit_window_rejoin(snap.get("rows") or [], pit_loss=pit_loss, limit=8)
    if not rejoins:
        return ""
    parts = []
    for r in rejoins:
        if r["ahead_code"]:
            parts.append(f"{r['code']} P{r['pos']}→P{r['rejoin_pos']} ({r['ahead_code']} +{r['ahead_gap']:.1f}s arkası)")
        else:
            parts.append(f"{r['code']} P{r['pos']}→P{r['rejoin_pos']}")
    return (
        f"PİT PENCERESİ (yeşil bayrak varsayımı={pit_loss:.0f} sn, SC/VSC altında daha düşüktür): "
        + " · ".join(parts)
    )


def _sec_float(v: Any) -> float | None:
    if isinstance(v, (int, float)) and v > 0:
        return float(v)
    return None


def qualifying_projection(rows: list[dict], *, session_phase: str | None = None) -> list[dict[str, Any]]:
    """Project qualifying push-lap times from current splits + personal-best remaining sectors."""
    if not rows:
        return []
    fb: list[float | None] = [None, None, None]
    for r in rows:
        for i, keys in enumerate((("bs1", "s1"), ("bs2", "s2"), ("bs3", "s3"))):
            for k in keys:
                val = _sec_float(r.get(k))
                if val is not None and (fb[i] is None or val < fb[i]):
                    fb[i] = val

    out: list[dict[str, Any]] = []
    for r in rows:
        code = r.get("code")
        if not code:
            continue
        cur = [_sec_float(r.get("s1")), _sec_float(r.get("s2")), _sec_float(r.get("s3"))]
        bst = [_sec_float(r.get("bs1")), _sec_float(r.get("bs2")), _sec_float(r.get("bs3"))]
        best_lap = _sec_float(r.get("best"))
        if cur[0] is None and cur[1] is None:
            continue
        parts: list[float] = []
        approx = False
        ok = True
        for i in range(3):
            if cur[i] is not None:
                parts.append(cur[i])
            elif bst[i] is not None:
                parts.append(bst[i])
            elif fb[i] is not None:
                parts.append(fb[i])
                approx = True
            else:
                ok = False
                break
        if not ok:
            continue
        proj = sum(parts)
        if best_lap is not None and proj > best_lap * OUTLIER_HIGH_RATIO:
            continue
        eff = min(best_lap, proj) if best_lap is not None else proj
        out.append({
            "code": str(code),
            "pos": int(r.get("pos") or 99),
            "proj_time": round(proj, 3),
            "best": round(best_lap, 3) if best_lap is not None else None,
            "delta": round(proj - best_lap, 3) if best_lap is not None else None,
            "eff": eff,
            "approx": approx,
        })

    if not out:
        return []
    phase = (session_phase or "").upper()
    cutoff = 10 if "Q2" in phase or "SQ2" in phase else (0 if ("Q3" in phase or "SQ3" in phase) else 15)
    out.sort(key=lambda x: (x["eff"], x["pos"]))
    res: list[dict[str, Any]] = []
    for idx, item in enumerate(out, 1):
        res.append({
            "code": item["code"],
            "pos": item["pos"],
            "proj_pos": idx,
            "proj_time": item["proj_time"],
            "best": item["best"],
            "delta": item["delta"],
            "approx": item["approx"],
            "at_risk": bool(cutoff and idx > cutoff),
        })
    return res


def _fmt_lap(sec: float) -> str:
    m = int(sec // 60)
    rem = sec - m * 60
    return f"{m}:{rem:06.3f}" if m else f"{rem:.3f}"


def qualifying_proj_block(snap: dict) -> str:
    """Compact deterministic qualifying projection block for the LLM briefing."""
    stype = snap.get("session_type") or points.session_type(snap.get("session"))
    if not stype.get("is_qualifying"):
        return ""
    projs = qualifying_projection(snap.get("rows") or [], session_phase=snap.get("phase") or snap.get("session"))
    if not projs:
        return ""
    parts = []
    for p in projs[:12]:
        dtxt = f", {p['delta']:+.3f}s" if p["delta"] is not None else ""
        approx = "≈" if p["approx"] else ""
        risk = " [RİSK]" if p["at_risk"] else ""
        parts.append(f"{p['code']} P{p['proj_pos']} ({approx}{_fmt_lap(p['proj_time'])}{dtxt}){risk}")
    return "SIRALAMA PROJEKSİYONU (PROJ): " + " · ".join(parts)

