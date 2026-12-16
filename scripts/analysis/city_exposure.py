"""Veto a breadth reversal if this city did not participate in similar months."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET, votes
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_paired_study import summarize
from .city_relative import GAP
from .city_reversal_metrics import paired
from .city_timing import decide as prior_rule
from .city_turn_gate import score

PAIRS = ("P-U", "P-F", "P-A", "P-R", "P-D", "A-U", "R-U", "D-U")
REASONS = ("short_history", "no_match", "tie", "against", "follow")


def market(basket: dict | None) -> int:
    return direction(basket["up"] - basket["down"]) if basket else 0


def history(
    prices: Calendar, ref: Calendar, current: date, at: date
) -> list[tuple[int, dict[str, float]]] | None:
    result = []
    for lag in range(1, 13):
        m = add_months(current, -lag)
        basket = votes(ref, m, at)
        entry = prices.get(m)
        if not basket or not entry or entry[0] > at:
            return None
        result.append((market(basket), entry[1]))
    return result


def decide(
    city: str,
    prior: dict,
    basket: dict | None,
    previous: list[tuple[int, dict[str, float]]] | None,
) -> dict:
    old = prior["forecast_pct"]
    u, a = old["U"], old["A"]
    check = prior_rule(u, prior["high_risk"], basket, False)["forecast_pct"]
    if any(check[k] != old[k] for k in ("F", "A")):
        raise ValueError("unmatched prior risk or basket")
    pct = {"U": u, "A": a, "F": old["F"], "P": u, "R": u, "D": u}
    evidence = None
    reason = None
    if a != u:
        reason = "short_history"
        if previous is not None:
            target = market(basket)
            sides = [direction(values[city] - 100) * target for _, values in previous]
            matched = [
                s for (m, _), s in zip(previous, sides, strict=True) if m == target
            ]
            evidence = {
                "match": len(matched),
                "same": matched.count(1),
                "opposite": matched.count(-1),
                "unconditional_net": sum(sides),
            }
            if not matched:
                reason = "no_match"
            elif sum(matched) == 0:
                reason = "tie"
            elif sum(matched) < 0:
                reason = "against"
            else:
                reason = "follow"
                pct["P"] = a
            pct["R"] = a
            pct["D"] = a if sum(sides) > 0 else u
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
        "reason": reason,
        "evidence": evidence,
    }


def project(prices: Calendar, ref: Calendar, w: dict, stage: str) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    base = origin.replace(day=1)
    last = add_months(base, -GAP[stage])
    basket = votes(ref, last, at)
    if (
        origin.day != 12
        or not origin <= at < add_months(base, 1)
        or (at == origin) != (stage == "initial")
        or (stage == "revision" and at != prices[last][0])
        or max(m for m, (d, _) in prices.items() if d <= at) != last
        or w["target_month"] != str(add_months(base, 6))[:7]
        or w["reference_month"] != str(last)[:7]
        or w["cities"].keys() != prices[last][1].keys()
        or set(w["cities"]).intersection((*BASKET, *HOLDOUT_CITIES))
        or w["basket"] != basket
    ):
        raise ValueError("inconsistent city or release schedule")
    previous = history(prices, ref, last, at) if basket else None
    return {
        **{k: w[k] for k in ("origin", "issued_on", "target_month", "reference_month")},
        "market_sign": market(basket),
        "ready": previous is not None,
        "cities": {k: decide(k, c, basket, previous) for k, c in w["cities"].items()},
    }


def summary(rows: list[dict]) -> dict:
    amendments = [c for w in rows for c in w["cities"].values() if c["reason"]]
    return {
        **summarize(rows, PAIRS),
        "amendments": {
            reason: paired([c for c in amendments if c["reason"] == reason], "A", "U")
            for reason in REASONS
        },
    }


def evaluate(
    prices: Calendar, ref: Calendar, prior: dict, stage: str, primary: bool
) -> dict:
    windows = prior["windows"]
    calls = [project(prices, ref, w, stage) for w in windows]
    rows = [score(prices, c, w) for c, w in zip(calls, windows, strict=True)]
    ready = [w for w in rows if w["ready"]]
    if (
        len(rows) != (175 if primary else 156)
        or rows[-70]["origin"] != "2020-07-12"
        or not ready
        or rows[-len(ready) :] != ready
    ):
        raise ValueError("changed calendar or interrupted history")
    out: dict = {"windows": rows}
    for period, ws in (
        ("all", rows),
        ("recent", rows[-70:]),
        ("matched", rows[-156:]),
        ("ready", ready),
    ):
        if period == "matched" and not primary:
            continue
        stats = summary(ws)
        if period != "ready" and any(
            stats["scores"][k] != prior[period]["scores"][k] for k in ("U", "F", "A")
        ):
            raise ValueError("changed coverage or baseline scores")
        out[period] = stats
    return out
