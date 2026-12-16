"""Score common market turns once, and city calls on their full original calendar."""

from __future__ import annotations

from fractions import Fraction

import numpy as np

from .city_breadth_trend import market_outcome
from .city_calibration_panel import Calendar
from .city_paired_study import decision, month_counts, summarize
from .city_pressure import CONTROLS, apply
from .city_reversal_metrics import paired
from .city_turn_gate import score

PAIRS = (
    tuple(f"N-{k}" for k in ("U", "F", "A", *CONTROLS))
    + ("A-U",)
    + tuple(f"{k}-A" for k in CONTROLS)
)


def brier(calls: list[dict], rows: list[dict] | None = None) -> dict:
    days = tuple(w["origin"] for w in calls)
    loss = np.zeros((len(calls), 3))
    for i, w in enumerate(calls):
        if not w["probabilities"]:
            continue
        if rows is None:
            signs = [w["observed_sign"]] if w["observed_sign"] else []
        else:
            signs = [
                c["observed_sign"] for c in rows[i]["cities"].values() if c["eligible"]
            ]
        b, n = (float(Fraction(w["probabilities"][k])) for k in ("B", "N"))
        for side in signs:
            y = int(side != w["side"])
            loss[i] += 1, (b - y) ** 2, (n - y) ** 2
    count, old, new = loss.sum(axis=0)
    intervals = {}
    for length in (12, 24):
        size, base, candidate = (month_counts(days, length) @ loss).T
        intervals[length] = (
            np.quantile((candidate - base) / size, [0.025, 0.975]).tolist()
            if np.all(size > 0)
            else None
        )
    return {
        "n": int(count),
        "B": float(old / count) if count else None,
        "N": float(new / count) if count else None,
        "intervals": intervals,
    }


def market_scores(ref: Calendar, calls: list[dict]) -> dict:
    rows = [market_outcome(ref, w) if w["side"] else w for w in calls]
    return {
        "windows": rows,
        "all": {"brier": brier(rows)},
        "recent": {"brier": brier(rows[-70:])},
    }


def alerts(rows: list[dict], key: str) -> dict:
    groups = {}
    for w in rows:
        changed = [
            c
            for c in w["cities"].values()
            if c["forecast_sign"][key] != c["forecast_sign"]["A"]
        ]
        if changed:
            groups[w["origin"]] = changed
    cells = [c for group in groups.values() for c in group]
    return {
        "months": list(groups),
        "total": paired(cells, key, "A"),
        "starts": paired([c for c in cells if c["start"][key]], key, "A"),
    }


def evaluate(cal: Calendar, calls: list[dict], prior: dict) -> dict:
    windows = prior["windows"]
    matched = calls[-len(windows) :]
    previous: dict[str, int] = {}
    projected = [
        apply(call, w, previous) for call, w in zip(matched, windows, strict=True)
    ]
    rows = [score(cal, c, w) for c, w in zip(projected, windows, strict=True)]
    out: dict = {"windows": rows}
    for key, start in (("all", 0), ("recent", -70), ("matched", -156)):
        if key not in prior:
            continue
        group = rows[start:]
        stats = summarize(group, PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in "UFA"):
            raise ValueError("changed reference scores")
        out[key] = {
            **stats,
            "brier": brier(matched[start:], group),
            "alerts": {k: alerts(group, k) for k in ("N", "T", "R")},
        }
    return out


def checks(panel: dict) -> dict:
    result = decision(panel, "N", CONTROLS)
    stats = panel["initial"]["all"]
    result["years_vs_A"] = all(v["N-A"] >= 0 for v in stats["omit_year"].values())
    result["blocks_vs_A"] = all(
        v["N-A"]["hit_delta_pp"][0] > 0 for v in stats["intervals"].values()
    )
    return result


def probability_gate(panel: dict) -> bool:
    for stage in ("initial", "revision"):
        for period in ("all", "recent"):
            b = panel[stage][period]["brier"]
            if not b["n"] or b["N"] >= b["B"]:
                return False
    return all(
        v is not None and v[1] < 0
        for v in panel["initial"]["all"]["brier"]["intervals"].values()
    )
