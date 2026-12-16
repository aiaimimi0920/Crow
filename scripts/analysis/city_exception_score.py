"""Separate city exceptions from market-wide errors, strictly after the calls."""

from collections import Counter, defaultdict
from itertools import groupby
from statistics import mean

from .city_direction import direction
from .city_direction_metrics import scores


def rank_summary(items):
    ordered = sorted(items, reverse=True)
    total = best = top = 0
    for i, (_, group) in enumerate(groupby(ordered, key=lambda x: x[0])):
        total += sum(gain for _, gain in group)
        if i == 0:
            top = total
        best = max(total, best)
    misses = [q for q, g in items if g > 0]
    hits = [q for q, g in items if g < 0]
    rate = (
        mean((1 + int(x > y) - int(x < y)) / 2 for x in misses for y in hits)
        if misses and hits
        else None
    )
    return rate, top, best


def breakdown(rows, history, groups):
    cats = {"all": Counter(), "enabled": Counter()}
    detail = defaultdict(Counter)
    rates = {a: [] for a in ("B", "weak", "R", "A")}
    ceiling = Counter()
    first = None
    enabled = []
    subsets = defaultdict(list)
    for row, h in zip(rows, history, strict=True):
        if row["origin"] != h["origin"]:
            raise ValueError("unmatched risk trace")
        votes = Counter()
        outcomes = Counter()
        for k, c in row["cities"].items():
            g = groups[k]
            votes[g] += c["forecast_sign"]["N"]
            outcomes[g] += c["observed_sign"]
        net = sum(votes.values())
        truth = sum(outcomes.values())
        bins = defaultdict(list)
        for k, c in row["cities"].items():
            s = c["forecast_sign"]["N"]
            g = groups[k]
            y = c["observed_sign"]
            majority = direction(net - votes[g])
            actual = direction(truth - outcomes[g])
            if s == y:
                cat = "correct"
            elif not s or not y or not majority:
                cat = "neutral"
            elif s != majority:
                cat = "dissent"
            elif s == actual:
                cat = "exception"
            elif not actual:
                cat = "market_tie"
            else:
                cat = "market_miss"
            for name in ("joint", g):
                detail[name][cat] += 1
            cats["all"][cat] += 1
            if k not in h["scores"]:
                continue
            if not s or s != majority:
                raise ValueError("ineligible score")
            cats["enabled"][cat] += 1
            first = first or row["origin"]
            enabled.append(c)
            subsets[g].append(c)
            score = {**h["scores"][k], "weak": -abs(c["forecast_pct"]["N"])}
            bins[g, s].append((score, -s * y))
            if c["forecast_sign"]["B"] != s:
                detail[g]["B_" + cat] += 1
                detail["joint"]["B_" + cat] += 1
        for arm, values in rates.items():
            this = []
            for items in bins.values():
                rate, top, best = rank_summary([(q[arm], gain) for q, gain in items])
                if rate is not None:
                    this.append(rate)
                ceiling[arm + "_top"] += top
                ceiling[arm + "_ceiling"] += best
            if this:
                values.append(mean(this))
    return {
        "first": first,
        "composition": cats,
        "by_group": dict(detail),
        "enabled": {a: scores(enabled, a) for a in "NBDRAH"},
        "enabled_groups": {
            g: {"n": len(cs), "scores": {a: scores(cs, a) for a in "NBDRAH"}}
            for g, cs in subsets.items()
        },
        "ranking": {
            a: {"months": len(v), "mean": mean(v) if v else None}
            for a, v in rates.items()
        },
        "retrospective": dict(ceiling),
    }
