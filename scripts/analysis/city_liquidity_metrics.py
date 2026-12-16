"""Measure reversals and contiguous error spells without feeding outcomes into forecasts."""

from __future__ import annotations

from collections import Counter
from datetime import date
from itertools import groupby

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_breadth_metrics import summarize
from .city_credit_metrics import acceptable
from .city_direction_metrics import hit, scores
from .city_reversal_metrics import paired

POLICIES = ("initial", "candidate")


def spells(cs: list[dict], policy: str) -> dict:
    runs = []
    for correct, group in groupby(cs, key=lambda c: hit(c, policy)):
        size = sum(1 for _ in group)
        if not correct:
            runs.append(size)
    return {
        "wrong": sum(runs),
        "runs": len(runs),
        "longest": max(runs, default=0),
        "long_runs": sum(r >= 4 for r in runs),
        "long_errors": sum(r for r in runs if r >= 4),
    }


def zones(cs: list[dict]) -> list[str]:
    last = None
    out = []
    for i, c in enumerate(cs):
        if i and cs[i - 1]["observed_sign"] != c["observed_sign"]:
            last = i
        if last is not None and i - last < 6:
            out.append("turn")
        else:
            out.append("unknown" if i < 6 else "outside")
    return out


def episodes(ws: list[dict]) -> dict:
    if ws:
        start = date.fromisoformat(ws[0]["origin"]).replace(day=1)
        if any(
            str(add_months(start, i))[:7] != w["origin"][:7] for i, w in enumerate(ws)
        ):
            raise ValueError("cannot count runs across a calendar gap")
    by_city = {}
    buckets: dict[str, list[dict]] = {k: [] for k in ("turn", "unknown", "outside")}
    for city in TRAIN_CITIES:
        cs = [w["cities"][city] for w in ws]
        by_city[city] = {k: spells(cs, k) for k in POLICIES}
        for z, c in zip(zones(cs), cs, strict=True):
            buckets[z].append(c)
    totals = {}
    for k in POLICIES:
        totals[k] = {
            key: sum(s[k][key] for s in by_city.values())
            for key in ("wrong", "runs", "long_runs", "long_errors")
        }
        totals[k]["longest"] = max(s[k]["longest"] for s in by_city.values())
    return {
        "by_city": by_city,
        "totals": totals,
        "target_zones": {
            z: {"n": len(rows), **{k: scores(rows, k) for k in POLICIES}}
            for z, rows in buckets.items()
        },
    }


def _risk(cs: list[dict]) -> dict:
    wrong = sum(not hit(c, "initial") for c in cs)
    return {"n": len(cs), "wrong": wrong, "error_rate": wrong / len(cs) if cs else None}


def measures(ws: list[dict], *, intervals: bool = False) -> dict:
    cs = [c for w in ws for c in w["cities"].values()]
    ready = [
        c
        for w in ws
        if w["money"]["sign"]
        for c in w["cities"].values()
        if c["slowing"]
    ]
    return {
        **summarize(ws, intervals=intervals),
        "monthly_states": dict(Counter(w["money"]["state"] for w in ws)),
        "pivot": scores(cs, "pivot"),
        "local_only": scores(cs, "local_only"),
        "conflict": _risk([c for c in ready if c["switch"]]),
        "agreement": _risk([c for c in ready if not c["switch"]]),
        "six_offsets": [
            paired(
                [
                    c
                    for w in ws
                    if int(w["origin"][5:7]) in (m, m + 6)
                    for c in w["cities"].values()
                ],
                "candidate",
                "initial",
            )
            for m in range(1, 7)
        ],
    }


def evaluate(ws: list[dict], aggregate: bool) -> dict:
    return {
        "windows": ws,
        "all": measures(ws, intervals=aggregate),
        "recent": measures(
            [w for w in ws if w["origin"][:7] >= "2020-07"], intervals=aggregate
        ),
        "newer": measures([w for w in ws if w["newer"]]),
        "not_newer": measures([w for w in ws if not w["newer"]]),
        "episodes": episodes(ws) if aggregate else None,
    }


def decision(proxy: dict) -> dict:
    day = proxy["aggregate"]["initial"]
    main = day["all"]
    new = proxy["aggregate"]["revision"]
    a, b = [main["overall"][k] for k in POLICIES]
    checks = {
        "initial": acceptable(main, gain=True)
        and a["balanced"] is not None
        and b["balanced"] is not None
        and b["balanced"] > a["balanced"],
        "beats_controls": b["hits"]
        > max(main["pivot"]["hits"], main["local_only"]["hits"]),
        "three_cities": sum(x["net"] > 0 for x in main["by_city"].values()) >= 3,
        "exclude_year": bool(main["exclude_year"])
        and all(x["net"] >= 0 for x in main["exclude_year"].values()),
        "recent": acceptable(day["recent"], gain=True),
        "revision": all(acceptable(new[k], gain=False) for k in ("all", "recent")),
        "two_bands": sum(
            acceptable(s["initial"]["all"], gain=True) for s in proxy["sizes"].values()
        )
        >= 2,
    }
    return {"checks": checks, "eligible_for_comparison": all(checks.values())}
