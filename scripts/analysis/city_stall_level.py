"""Keep a slowdown reversal only when the market's residual pace is small."""

from __future__ import annotations

from datetime import date
from statistics import median

from .city_barometer import BASKET
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_paired_study import decision, summarize
from .city_stall import project
from .city_turn_gate import score

CONTROLS = ("J", "V", "S", "H")
PAIRS = (
    tuple(f"G-{k}" for k in ("U", "F", "A", *CONTROLS))
    + ("A-U",)
    + tuple(f"{k}-A" for k in CONTROLS)
)


def gate(cell: dict, market: list[float], latest: float | None) -> dict:
    flags = cell["flags"]
    pct = {k: cell["forecast_pct"][k] for k in ("U", "F", "A", "J")}
    side = direction(pct["U"])
    triggers = {}
    if flags:
        if latest is None or len(market) != 2 or not side:
            raise ValueError("agreed direction without observed pace")
        small = direction(side * market[1] - 0.3) <= 0
        triggers = {
            "G": flags["J"] and small,
            "V": flags["L"] and small,
            "S": small,
            "H": flags["J"] and direction(side * latest - 0.1) <= 0,
        }
    for k in ("G", "V", "S", "H"):
        pct[k] = -pct["U"] / 2 if triggers.get(k) else pct["A"]
    return {
        "local": cell["local"],
        "flags": flags,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def predict(cal: Calendar, ref: Calendar, stage: str, prior: dict) -> dict:
    call = project(cal, ref, stage, prior)
    latest = None
    if call["market"]:
        month = date.fromisoformat(call["reference_month"] + "-01")
        latest = median(ref[month][1][k] - 100 for k in BASKET)
    return {
        **call,
        "latest": latest,
        "cities": {
            k: gate(c, call["market"], latest) for k, c in call["cities"].items()
        },
    }


def events(rows: list[dict], keep: bool) -> dict:
    groups: dict[str, list] = {}
    for w in rows:
        for c in w["cities"].values():
            s = c["forecast_sign"]
            if s["J"] != s["A"] and (s["G"] == s["J"]) == keep:
                groups.setdefault(w["reference_month"], []).append(c)
    cells = [c for group in groups.values() for c in group]
    return {
        "months": list(groups),
        "n": len(cells),
        "from_up": sum(c["forecast_sign"]["U"] > 0 for c in cells),
        "gained_by_j": sum(
            c["observed_sign"] == c["forecast_sign"]["J"] for c in cells
        ),
        "lost_by_j": sum(c["observed_sign"] == c["forecast_sign"]["A"] for c in cells),
    }


def evaluate(
    cal: Calendar, ref: Calendar, stage: str, timing: dict, prior: dict
) -> dict:
    windows = timing["windows"]
    calls = [predict(cal, ref, stage, w) for w in windows]
    rows = []
    for call, w, old in zip(calls, windows, prior["windows"], strict=True):
        if any(call[k] != old[k] for k in ("origin", "issued_on", "market")):
            raise ValueError("changed reference schedule or prices")
        row = score(cal, call, w)
        for k, c in row["cities"].items():
            before = old["cities"][k]
            if any(
                c[field] != before[field]
                for field in ("flags", "local", "observed_pct")
            ) or any(
                c["forecast_pct"][key] != before["forecast_pct"][key] for key in "UFAJ"
            ):
                raise ValueError("changed baseline or slowdown rule")
        rows.append(row)
    result: dict = {"windows": rows}
    for key in ("all", "recent", "matched"):
        if key not in prior:
            continue
        group = rows[{"all": 0, "recent": -70, "matched": -156}[key] :]
        stats = summarize(group, PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in "UFAJ"):
            raise ValueError("changed comparison set")
        result[key] = {
            **stats,
            "kept": events(group, True),
            "vetoed": events(group, False),
        }
    return result


def gates(panel: dict) -> dict:
    checks = decision(panel, "G", CONTROLS)
    initial = panel["initial"]["all"]
    checks["years_vs_A"] = all(v["G-A"] >= 0 for v in initial["omit_year"].values())
    checks["blocks_vs_A"] = all(
        v["G-A"]["hit_delta_pp"][0] > 0 for v in initial["intervals"].values()
    )
    return checks
