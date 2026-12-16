"""Separate the timing and breadth of relative turnover from price momentum."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from itertools import combinations
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from . import city_resale_buyersplit as prior
from . import city_resale_dualorigin as union
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_offerlead import watch

ARMS = prior.ARMS
PAIRS = prior.PAIRS
audit = prior.audit
extra_checks = prior.extra_checks
METRICS = ("mix", "resale", "price")


def order(a, b):
    return int(a[0] > b[1]) - int(b[0] > a[1])


def feature(v, pair, m, k, at):
    resale, new = v
    r, n = [prices(cal, m, k, 3, at) for cal in pair]

    def relative(s):
        return Fraction(prod(2 * q + s for q in r), prod(2 * q - s for q in n))

    return {
        "mix": (resale[0] / new[1], resale[1] / new[0]),
        "resale": resale,
        "price": (relative(-1), relative(1)),
    }


def panel(inputs, pair, info):
    m = date.fromisoformat(info["reference_month"] + "-01")
    return {
        k: feature(v, pair, m, k, info["issued_on"])
        for k, v in inputs.get(info["origin"], {}).items()
        if k in pair[0][m]["ticks"]
    }


def leaders(batch, k):
    n = len(batch) - 1
    v = batch[k]

    def wins(metric, side):
        return (
            n >= 2
            and 3 * sum(order(v[metric], u[metric]) == side for u in batch.values())
            >= 2 * n
        )

    mix = wins("mix", 1)
    price = wins("price", 1)
    rising = mix and v["mix"][0] > 1
    return {
        "B": rising and price,
        "C": rising,
        "Y": price,
        "P": mix and price,
        "H": rising and price and v["resale"][0] > 1,
        "R": rising and wins("price", -1),
    }


def replay(windows, clock, book, ids, train):
    data, (base, inputs, flags) = book
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        obs = panel(inputs, base[0], clock[t])
        chosen = watch(w["cities"], base[0][0], clock[t]) if obs else set()
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = dict.fromkeys(ARMS, f["B"])
            p.update(N=f["N"], D=f["D"])
            if k in chosen and k in obs:
                p.update({a: -f["B"] / 2 for a, yes in leaders(obs, k).items() if yes})
            cells[k] = {
                **project(c, p),
                "pair": flags.get(t, {}).get(k),
                "on": k in chosen,
            }
        out.append({"origin": t, "cities": cells})
    return out


def observed(pair, info, k, h):
    start = info["origin"][:7] if h == 6 else info["reference_month"]
    end = add_months(date.fromisoformat(start + "-01"), h)
    r, n = [prod(prices(cal, end, k, h)) for cal in pair]
    return {"level": r, "relative": Fraction(r, n)}


def counts(batch, actual):
    result = defaultdict(Counter)
    for i, j in combinations(batch, 2):
        votes = {
            metric: order(batch[i][metric], batch[j][metric]) for metric in METRICS
        }
        if actual[i] == actual[j]:
            continue
        outside = not {i, j} & {"北京", "深圳"}
        for metric, sign in votes.items():
            if not sign:
                continue
            right = sign * (actual[i] - actual[j]) > 0
            key = "win" if right else "loss"
            result[metric][key] += 1
            if all(votes.values()):
                result["common_" + metric][key] += 1
            if outside:
                result["outside_" + metric][key] += 1
            if votes["price"] * votes["mix"] < 0:
                result["opposed_" + metric][key] += 1
    return result


def measure(batch):
    vals = defaultdict(list)
    pairs = Counter()
    for scores in batch:
        for k, v in scores.items():
            n = v.total()
            pairs[k] += n
            vals[k].append(Fraction(v["win"] - v["loss"], n))
    return {
        k: {
            "n": pairs[k],
            "months": len(v),
            "mean": float(mean(v)),
            "without_best": float(mean(sorted(v)[:-1])) if len(v) > 1 else None,
        }
        for k, v in vals.items()
    }


def score(pair, windows, inputs):
    scores = defaultdict(list)
    for info in windows:
        batch = panel(inputs, pair, info)
        if len(batch) < 2:
            continue
        for h in (1, 3, 6):
            targets = {k: observed(pair, info, k, h) for k in batch}
            for name in ("level", "relative"):
                scores[f"{h}_{name}"].append(
                    counts(batch, {k: v[name] for k, v in targets.items()})
                )
    return {k: measure(v) for k, v in scores.items()}


def passed(metrics):
    q = metrics["6_level"]
    return (
        "common_mix" in q
        and "outside_mix" in q
        and q["outside_mix"]["mean"] > 0
        and q["common_mix"]["mean"]
        > max(0, q["common_resale"]["mean"], q["common_price"]["mean"])
    )
