"""Compare a local pace check and a fixed probability cut with the same U and F."""

from __future__ import annotations

from datetime import date
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_direction_metrics import error, hit, scores
from .city_propagation_metrics import better
from .city_region_metrics import contrasts
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_size_vote import change

PAIRS = ("L-U", "L-F", "Q-U", "Q-F", "F-U")


def pace(cal: Calendar, city: str, month: date, at: date) -> dict | None:
    for lag in range(6):
        entry = cal.get(add_months(month, -lag))
        if not entry or entry[0] > at or city not in entry[1]:
            return None
    a = change(cal, month, 3, city)
    d = change(cal, add_months(month, -3), 3, city)
    return {"recent_pct": a, "previous_pct": d, "change_sign": direction(a - d)}


def decide(u: float, f: float, b3: float | None, local: dict | None) -> dict:
    if f != u and f != -u / 2:
        raise ValueError("unexpected barometer amendment")
    if b3 is not None and not 0 <= b3 <= 1:
        raise ValueError("invalid probability")
    follow = local is not None and direction(f) * local["change_sign"] > 0
    pct = {
        "U": u,
        "F": f,
        "L": f if follow else u,
        "Q": -u / 2 if b3 is not None and b3 < 0.5 else u,
    }
    return {
        "pace": local,
        "b3": b3,
        "forecast_pct": pct,
        "forecast_sign": {key: direction(v) for key, v in pct.items()},
    }


def project(cal: Calendar, w: dict, stage: str) -> dict:
    at = date.fromisoformat(w["issued_on"])
    origin = date.fromisoformat(w["origin"])
    first = origin.replace(day=1)
    last = add_months(first, {"initial": -2, "revision": -1}[stage])
    if (
        origin.day != 12
        or not origin <= at < add_months(first, 1)
        or (at == origin) != (stage == "initial")
        or w["reference_month"] != str(last)[:7]
        or last != max(m for m, (available, _) in cal.items() if available <= at)
        or (stage == "revision" and cal[last][0] != at)
        or w["target_month"] != str(add_months(first, 6))[:7]
        or w["cities"].keys() != cal[last][1].keys()
        or (w["basket"] and w["basket"]["available_on"] > w["issued_on"])
    ):
        raise ValueError("misaligned local and reference clocks")
    cells = {}
    for k, prior in w["cities"].items():
        old = prior["forecast_pct"]
        b3 = prior["pooled"]["b3"] if prior["pooled"] else None
        cells[k] = decide(old["union"], old["candidate"], b3, pace(cal, k, last, at))
    return {
        **{k: w[k] for k in ("origin", "issued_on", "reference_month", "target_month")},
        "cities": cells,
    }


def score(cal: Calendar, call: dict, w: dict) -> dict:
    target = date.fromisoformat(call["target_month"] + "-01")
    ready = max(cal[add_months(target, -i)][0] for i in range(6))
    if str(ready) != w["label_ready"] or ready <= target:
        raise ValueError("changed outcome release")
    cells = {}
    for k, c in call["cities"].items():
        y = change(cal, target, 6, k)
        prior = w["cities"][k]
        if y != prior["observed_pct"] or direction(y) != prior["observed_sign"]:
            raise ValueError("changed outcome")
        cells[k] = {**c, "observed_pct": y, "observed_sign": direction(y)}
    return {**call, "cities": cells, "label_ready": str(ready)}


def pairs(cs: list[dict]) -> dict:
    return {p: paired(cs, p[0], p[2]) for p in PAIRS}


def summary(rows: list[dict]) -> dict:
    if not rows or any(w["cities"].keys() != rows[0]["cities"].keys() for w in rows):
        raise ValueError("unbalanced turn panel")
    days = [w["origin"] for w in rows]
    months = [list(w["cities"].values()) for w in rows]
    cells = [c for m in months for c in m]
    totals = {
        k: np.array(
            [[sum(hit(c, k) for c in m), sum(error(c, k) for c in m)] for m in months]
        )
        for k in ("U", "F", "L", "Q")
    }
    changes = {p: totals[p[0]] - totals[p[2]] for p in PAIRS}
    triggered = [c for c in cells if c["forecast_sign"]["Q"] != c["forecast_sign"]["U"]]
    return {
        "n": len(cells),
        "no_pace": sum(c["pace"] is None for c in cells),
        "scores": {k: scores(cells, k) for k in totals},
        "pairs": pairs(cells),
        "q_trigger": {
            "n": len(triggered),
            "mean_b3": mean(c["b3"] for c in triggered) if triggered else None,
            "u_accuracy": mean(hit(c, "U") for c in triggered) if triggered else None,
        },
        "by_truth": {
            str(s): pairs([c for c in cells if c["observed_sign"] == s])
            for s in (-1, 0, 1)
        },
        "from_u": {
            str(s): pairs([c for c in cells if c["forecast_sign"]["U"] == s])
            for s in (-1, 1)
        },
        "by_city": {
            k: pairs([w["cities"][k] for w in rows]) for k in rows[0]["cities"]
        },
        "omit_year": {
            y: {
                p: int(a[[d[:4] != y for d in days], 0].sum())
                for p, a in changes.items()
            }
            for y in sorted({d[:4] for d in days})
        },
        "intervals": contrasts(changes, days, len(cells)),
    }


def checks(panel: dict, rule: str) -> dict:
    gates = {}
    for stage in ("initial", "revision"):
        first = stage == "initial"
        for period in ("all", "recent"):
            g = panel[stage][period]["scores"]
            a = g[rule]
            for ref in ("U", "F"):
                b = g[ref]
                gates[f"{stage}_{period}_{ref}"] = (
                    better(a, b, first and ref == "U")
                    and (not first or a["hits"] > b["hits"])
                    and a["directional_n"] >= b["directional_n"]
                    and a["mae_pp"] <= b["mae_pp"] + EPSILON_PP
                )
    full = panel["initial"]["all"]
    key = rule + "-U"
    gates["truth"] = all(
        full["by_truth"][s][key]["n"] and full["by_truth"][s][key]["net"] >= 0
        for s in ("-1", "1")
    )
    gates["years"] = min(y[key] for y in full["omit_year"].values()) >= 0
    gates["blocks"] = all(
        v[key]["hit_delta_pp"][0] > 0 for v in full["intervals"].values()
    )
    return gates
