"""Audit upside history in months not used for the current three-month price call."""

from collections import defaultdict
from datetime import date
from fractions import Fraction

from . import city_resale_riderank as region
from .city_pmi_once import prices

ARMS = region.ARMS
PAIRS = region.PAIRS
KEYS = ("up", "count", "down", "absolute", "latest", "price", "random")
PRIMARY = {"北京", "武汉", "宜昌", "温州"}


def history(ticks):
    if len(ticks) != 27:
        raise ValueError("need 27 uninterrupted months")
    past = ticks[:-3]
    up = sum(max(x - 1000, 0) for x in past)
    down = sum(max(1000 - x, 0) for x in past)
    return (
        up,
        sum(x > 1000 for x in past),
        down,
        up + down,
        sum(max(x - 1000, 0) for x in ticks[3:]),
    )


def replay(windows, clock, book, ids, train):
    _, ((cal, _), (mapping, _)) = book
    out = region.replay(windows, clock, book, ids, train)
    for w in out:
        t = w["origin"]
        if t < "2015-05":
            continue
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        for k, c in w["cities"].items():
            if c["forecast_sign"]["D"] < 0:
                v = history(prices(cal, m, k, 27, info["issued_on"]))
                c["stretch"] = (mapping[k], (*v, c["forecast_pct"]["D"], 0))
    return out


def select(cs, index, n):
    return region.allocation({k: c["stretch"][1][index] for k, c in cs.items()}, n)


def summary(rows, start, end, drop):
    n = miss = places = 0
    by_city = defaultdict(Fraction)
    by_month = defaultdict(Fraction)
    earned = dict.fromkeys(KEYS, Fraction())
    large = earned.copy()
    for i, w in enumerate(rows):
        if not start <= w["origin"][:7] <= end:
            continue
        cs = {k: c for k, c in w["cities"].items() if k not in drop and "stretch" in c}
        budget = len(cs) // 4
        n += len(cs)
        places += budget
        hits = {k for k, c in cs.items() if c["observed_sign"] > 0}
        miss += len(hits)
        if not hits or not budget:
            continue
        ranks = {key: select(cs, j, budget) for j, key in enumerate(KEYS)}
        for k in hits:
            for key, values in ranks.items():
                earned[key] += values[k]
                if cs[k]["observed_pct"] >= 1:
                    large[key] += values[k]
            gap = ranks["up"][k] - ranks["price"][k]
            by_city[k] += gap
            by_month[i] += gap
    diff = earned["up"] - earned["price"]
    anchors = [i for i, w in enumerate(rows) if start <= w["origin"][:7] <= end]
    windows = [
        sum(by_month.get(j, Fraction()) for j in anchors[i : i + 6])
        for i in range(len(anchors) - 5)
    ]
    return {
        "rows": n,
        "misses": miss,
        "places": places,
        "earned": {k: str(v) for k, v in earned.items()},
        "large": {k: str(v) for k, v in large.items()},
        "difference": {k: str(v) for k, v in sorted(by_city.items()) if v},
        "without_city": str(diff - max([0, *by_city.values()])),
        "without_half": str(diff - max([0, *windows])),
    }


def weighted(cs, index):
    return sum(
        (v for k, v in select(cs, index, 1).items() if cs[k]["observed_sign"] > 0),
        Fraction(),
    )


def contrast(rows):
    by_area = defaultdict(Fraction)
    by_budget = defaultdict(Fraction)
    within = places = 0
    for w in rows:
        groups = defaultdict(dict)
        cities = {}
        for k, c in w["cities"].items():
            if "stretch" in c:
                q = c["stretch"][0]
                groups[q][k] = c
                if c["mobility"]:
                    cities[k] = c
        for group in groups.values():
            if len(group) >= 2:
                within += 1
                for index in (0, 3, 5, 6):
                    by_area[KEYS[index]] += weighted(group, index)
        if not cities:
            continue
        a = region.groups(w)
        n = len(a) // 4
        places += n
        weights = region.allocation({q: v[0][0] for q, v in a.items()}, n)
        city_scores = {k: c["mobility"][2] for k, c in cities.items()}
        for name, count in (("full", len(cities) // 4), ("capped", n)):
            allocation = region.allocation(city_scores, count)
            by_budget[name] += sum(
                v for k, v in allocation.items() if cities[k]["observed_sign"] > 0
            )
        for q, weight in weights.items():
            for index in (0, 5, 6):
                by_budget[KEYS[index]] += weight * weighted(groups[q], index)
    return {
        "within": within,
        "local": {k: str(v) for k, v in by_area.items()},
        "places": places,
        "budget": {k: str(v) for k, v in by_budget.items()},
    }


def audit(rows):
    z = region.audit(rows)
    change = contrast(rows)
    for key, base in (("price", "watch"), ("random", "within_random")):
        if Fraction(change["budget"][key]) != Fraction(z["one_slot"]["totals"][base]):
            raise ValueError("changed regional allocation")
    if Fraction(change["budget"]["full"]) != Fraction(
        z["mobility"]["all"]["capture"]["passengers"]
    ):
        raise ValueError("changed city allocation")
    studies = {
        "all": ("2015-05", "2026-04", set()),
        "early": ("2015-05", "2024-03", set()),
        "late": ("2023-09", "2026-04", set()),
        "outside_capital": ("2015-05", "2026-04", {"北京"}),
        "outside_four": ("2015-05", "2026-04", PRIMARY),
    }
    return {
        **z,
        "capacity": change,
        "warnings": {k: summary(rows, *args) for k, args in studies.items()},
    }


def extra_checks(stats, transfer, checks):
    region.extra_checks(stats, transfer, checks)
    for name, panel in (("joint", stats["joint"]), ("other", transfer["market16"])):
        z = panel["all"]["audit"]
        for period in ("early", "late"):
            s = z["warnings"][period]
            v = s["earned"]
            checks[name + "_warning_" + period] = (
                all(
                    Fraction(v["up"]) > Fraction(v[k])
                    for k in ("price", "random", "absolute")
                )
                and min(Fraction(s[k]) for k in ("without_half", "without_city")) > 0
            )
        local = z["capacity"]["local"]
        checks[name + "_local"] = bool(local) and all(
            Fraction(local["up"]) > Fraction(local[k]) for k in ("price", "random")
        )
    return {}
