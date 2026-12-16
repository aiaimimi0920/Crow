"""Negative control: rotate whole new-home histories, recomputing every peer edge."""

from collections import Counter
from datetime import date
from fractions import Fraction
from math import fsum

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_pmi_once import prices
from .city_resale_leaderbase import bounds


def shifted(keys, resale, new, offset):
    other = keys[offset:] + keys[:offset]
    values = {
        k: (resale[k][0], resale[k][0] - new[j][0])
        for k, j in zip(keys, other, strict=True)
    }
    selected = set()
    for k, j in zip(keys, other, strict=True):
        y, g = values[k]
        if y <= 1000 or g <= 1 or resale[k][1] <= max(1, new[j][1]):
            continue
        if all(y > u + 1 or g > d + 2 for name, (u, d) in values.items() if name != k):
            selected.add(k)
    return selected


def at_month(pair, m, at):
    first = min(pair[0])
    if add_months(m, -11) < first:
        return set(), [set() for _ in pair[0][first]["ticks"]]
    keys = sorted(pair[0][m]["ticks"])
    if len(keys) not in (16, 52) or set(keys) & set(HOLDOUT_CITIES):
        raise ValueError("wrong pool")

    def inputs(cal, k, end):
        y = cal[m]["ticks"][k][1]
        return y, bounds(y, prices(cal, m, k, 12, at), 1, False)[end]

    resale = {k: inputs(pair[0], k, 0) for k in keys}
    new = {k: inputs(pair[1], k, 1) for k in keys}
    pool = {k for k, (y, lo) in resale.items() if y > 1000 and lo > 1}
    return pool, [shifted(keys, resale, new, i) for i in range(len(keys))]


def opportunities(rows, pair, baseline, prior, cache):
    events = {(e["origin"], e["city"]): e for e in baseline}
    required = {(e["origin"], e["city"]) for e in prior if "L" in e["flags"]}
    calls = []
    for w in rows:
        t = w["origin"]
        stamp = (w["reference_month"], w["issued_on"])
        if stamp not in cache:
            m = date.fromisoformat(stamp[0] + "-01")
            cache[stamp] = at_month(pair, m, stamp[1])
        pool, sets = cache[stamp]
        eligible = {}
        for k, c in w["cities"].items():
            e = events.pop((t, k), None)
            j = c["forecast_pct"]["J"]
            if e and (e["issued"] != stamp[1] or e["j"] != j):
                raise ValueError("mismatched baseline")
            b = e["forecast"]["B"] if e else j
            if k in pool and b < 0:
                y = c["observed_pct"]
                eligible[k] = (c["observed_sign"], abs(-b / 2 - y) - abs(b - y))
        chosen = [sorted(keys.intersection(eligible)) for keys in sets]
        for k in chosen[0]:
            required.remove((t, k))
        calls.append((t, eligible, chosen))
    if events or required:
        raise ValueError("missing baseline or assignment")
    return calls


def measure(calls, i, n):
    wins = losses = 0
    errors = []
    expected = Fraction()
    for _, pool, choices in calls:
        pick = choices[i]
        if pick:
            expected += Fraction(
                len(pick) * sum(y for y, _ in pool.values()), len(pool)
            )
        for k in pick:
            y, e = pool[k]
            wins += y > 0
            losses += y < 0
            errors.append(e)
    return {
        "gained": wins,
        "lost": losses,
        "net": wins - losses,
        "mae_delta_pp": fsum(errors) / n,
        "expected": float(expected),
        "excess": float(wins - losses - expected),
    }


def grade(calls, n, ref):
    scores = [measure(calls, i, n) for i in range(len(calls[0][2]))]
    real = scores[0]
    if (
        any(real[k] != ref[k] for k in ("gained", "lost", "net"))
        or abs(real["mae_delta_pp"] - ref["mae_delta_pp"]) > 1e-10
    ):
        raise ValueError("not the original arm")
    better = [v for v in scores if v["net"] >= real["net"]]
    return {
        "scores": scores,
        "ge": len(better),
        "joint_ge": sum(v["mae_delta_pp"] <= real["mae_delta_pp"] for v in better),
        "excess_ge": sum(v["excess"] >= real["excess"] for v in scores),
    }


def stress(calls):
    by_city = Counter()
    years = Counter()
    spaced = outside = 0
    next_at = Counter()
    for index, (t, pool, picks) in enumerate(calls):
        years[t[:4]] += 0
        for k in picks[0]:
            y = pool[k][0]
            by_city[k] += y
            years[t[:4]] += y
            if index >= next_at[k]:
                spaced += y
                next_at[k] = index + 6
            if not ("2024-09" <= t < "2024-11" or "2025-12" <= t < "2026-05"):
                outside += y
    return {
        "cities": dict(by_city),
        "years": dict(years),
        "spaced": spaced,
        "drop_two": sum(sorted(years.values())[:-2]),
        "without_rallies": outside,
        "without_bj": by_city.total() - by_city["北京"],
        "without_bj_sz": by_city.total() - by_city["北京"] - by_city["深圳"],
    }


def evaluate(calls, prior):
    z = {"stress": stress(calls)}
    for tag, subset in (("all", calls), ("recent", calls[-70:])):
        r = prior[tag]
        z[tag] = grade(subset, r["n"], r["pairs"]["L-B"])
    z["passes"] = all(
        z[tag]["ge"] == z[tag]["excess_ge"] == 1
        and z[tag]["scores"][0]["net"] > 0
        and z[tag]["scores"][0]["mae_delta_pp"] <= 0
        for tag in ("all", "recent")
    ) and all(
        z["stress"][k] > 0
        for k in ("drop_two", "spaced", "without_rallies", "without_bj_sz")
    )
    return z
