"""Report timing gains separately from any same-day breadth gains."""

from __future__ import annotations

from collections import Counter
from datetime import date
from statistics import mean

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_decay_stability import blocks
from .city_direction_metrics import error, hit, scores
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP

BASE = "initial"
NEW = "candidate"


def _measure(cs: list[dict]) -> dict:
    flips = [c for c in cs if c["forecast_sign"][BASE] * c["forecast_sign"][NEW] < 0]
    return {
        **paired(cs, NEW, BASE),
        BASE: scores(cs, BASE),
        NEW: scores(cs, NEW),
        "reversals": paired(flips, NEW, BASE),
        "common": paired(
            [c for c in cs if c["forecast_sign"][BASE] and c["forecast_sign"][NEW]],
            NEW,
            BASE,
        ),
    }


def _intervals(ws: list[dict]) -> dict:
    start = date.fromisoformat(ws[0]["origin"]).replace(day=1)
    if any(w["origin"][:7] != str(add_months(start, i))[:7] for i, w in enumerate(ws)):
        raise ValueError("nonconsecutive month blocks")
    monthly = [list(w["cities"].values()) for w in ws]
    data = {
        "hits": [100 * mean(hit(c, NEW) - hit(c, BASE) for c in cs) for cs in monthly],
        "mae": [mean(error(c, NEW) - error(c, BASE) for c in cs) for cs in monthly],
    }
    return {size: blocks(data, size) for size in (12, 24)}


def summarize(ws: list[dict], *, intervals: bool = True) -> dict:
    years = sorted({w["origin"][:4] for w in ws})
    waits = [w["wait_days"] for w in ws if w.get("wait_days") is not None]
    return {
        "overall": _measure([c for w in ws for c in w["cities"].values()]),
        "by_city": {
            city: _measure([w["cities"][city] for w in ws]) for city in TRAIN_CITIES
        },
        "exclude_year": {
            y: paired(
                [c for w in ws if w["origin"][:4] != y for c in w["cities"].values()],
                NEW,
                BASE,
            )
            for y in years
        },
        "updates": len(waits),
        "wait_days": dict(Counter(waits)),
        "intervals": _intervals(ws) if intervals and ws else None,
    }


def _improves(group: dict) -> bool:
    o = group["overall"]
    a, b = o[BASE], o[NEW]
    return (
        o["net"] > 0
        and a["balanced"] is not None
        and b["balanced"] is not None
        and b["balanced"] > a["balanced"]
        and b["directional_n"] >= a["directional_n"]
        and o["mae_delta_pp"] <= EPSILON_PP
    )


def _three(group: dict) -> bool:
    return sum(c["net"] > 0 for c in group["by_city"].values()) >= 3


def selection(revision: dict, breadth: dict, sizes: dict) -> dict:
    main = revision["all"]
    tests = {
        "all": _improves(main),
        "reviewed": _improves(revision["reviewed"]),
        "three_cities": _three(main),
        "exclude_year": bool(main["exclude_year"])
        and all(x["n"] > 0 and x["net"] >= 0 for x in main["exclude_year"].values()),
        "two_bands": sum(x["overall"]["net"] > 0 for x in sizes.values()) >= 2,
    }
    size_tests = {
        "day_12": _improves(breadth["initial"]),
        "month_end": _improves(breadth["month_end"]),
        "three_cities": _three(breadth["initial"]),
    }
    return {
        "revision_checks": tests,
        "retain_separate_update": all(tests.values()),
        "breadth_checks": size_tests,
        "breadth_for_validation": all(size_tests.values()),
    }
