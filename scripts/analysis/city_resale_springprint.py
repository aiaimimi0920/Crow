"""Separate post-festival reversals from fixed February/March price seasonality."""

import csv
from collections import Counter
from datetime import date
from itertools import combinations
from math import prod

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_pmi_once import prices
from .city_reversal_metrics import paired

CONTROLS = "BMOCDLR"
PAIRS = (
    tuple("S-" + k for k in "AN" + CONTROLS)
    + tuple(k + "-A" for k in CONTROLS)
    + ("J-W", "W-A", "J-A")
)


def calendar(raw):
    dates = {}
    for row in csv.DictReader(raw.decode("utf8").splitlines()):
        d = date.fromisoformat(row["lunar_new_year"])
        if (
            d.month not in (1, 2)
            or d.year in dates
            or row["source"]
            != f"https://www.hko.gov.hk/en/gts/time/calendar/text/files/T{d.year}e.txt"
        ):
            raise ValueError("invalid lunar calendar")
        dates[d.year] = d.month
    if dates.keys() != set(range(2013, 2027)):
        raise ValueError("missing lunar dates")
    return dates


def choose(a, w, ticks, m, holiday):
    out = dict.fromkeys("S" + CONTROLS, a)
    out.update(W=w, J=w)
    if ticks is None:
        return out
    side = direction(a)
    if (
        len(ticks) != 4
        or side * (ticks[-1] - 1000) <= 0
        or side * (prod(ticks[:3]) - 10**9) >= 0
    ):
        return out
    first = m == holiday + 1
    filters = {
        "S": first,
        "B": m == 2,
        "M": m == 3,
        "O": m in (2, 3),
        "C": m == holiday,
        "D": m == holiday + 2,
        "L": True,
        "R": first,
    }
    for key, yes in filters.items():
        if yes and (side > 0 or key == "R"):
            out[key] = -a / 2
    if w == a:
        out["J"] = out["S"]
    return out


def replay(rows, book, holidays, actions):
    out = []
    start = min(book)
    remaining = set(actions)
    for row in rows:
        t = row["origin"]
        m = date.fromisoformat(row["reference_month"] + "-01")
        available = (m.year - start.year) * 12 + m.month - start.month >= 3
        cs = {}
        for k, c in row["cities"].items():
            ticks = prices(book, m, k, 4, row["issued_on"]) if available else None
            a = c["forecast_pct"]["A"]
            w = a
            if (t, k) in remaining:
                remaining.remove((t, k))
                w = -a / 2
            f = choose(a, w, ticks, m.month, holidays[m.year] if available else None)
            cs[k] = project(c, {**c["forecast_pct"], **f})
        out.append({**row, "cities": cs})
    if remaining:
        raise ValueError("unmatched wave action")
    return out


def permutation(months, holidays, years):
    jan = {y for y in years if holidays[y] == 1}

    def total(early):
        return sum(months[y, 2 if y in early else 3] for y in years)

    net = total(jan)
    draws = [total(set(ys)) for ys in combinations(years, len(jan))]
    return {
        "actual": net,
        "draws": len(draws),
        "at_least": sum(v >= net for v in draws),
        "fraction": sum(v >= net for v in draws) / len(draws),
        "min": min(draws),
        "max": max(draws),
    }


def events(rows):
    tape = []
    for w in rows:
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            if f["A"] != f["S"]:
                tape.append(
                    [
                        w["issued_on"],
                        w["reference_month"],
                        k,
                        w["origin"],
                        f["S"] * c["observed_sign"],
                        f["W"] != f["A"],
                    ]
                )
    return tape


def unique(tape):
    first = {}
    for day, m, k, t, gain, _ in sorted(tape):
        first.setdefault((m, k), gain)
    return {
        "n": len(first),
        "net": sum(first.values()),
        "outside": sum(v for (m, k), v in first.items() if not m.startswith("2023-")),
    }


def evaluate(rows, holidays, control, wave):
    result = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        z = summarize(seq, PAIRS)
        if (
            any(z["scores"][j] != control[tag]["scores"][j] for j in "NA")
            or z["scores"]["W"] != wave[tag]["scores"]["B"]
        ):
            raise ValueError("unmatched prior forecast")
        tape = events(seq)
        years = Counter()
        for _, m, _, _, gain, _ in tape:
            years[m[:4]] += gain
        z["audit"] = {
            "ledger": tape,
            "outside": sum(years.values()) - years["2023"],
            "drop_year": sum(years.values()) - max([0, *years.values()]),
            "years": dict(years),
        }
        result[tag] = z
    months = {}
    for w in rows:
        m = date.fromisoformat(w["reference_month"] + "-01")
        if m.month not in (2, 3) or m.year not in range(2014, 2026):
            continue
        if (m.year, m.month) in months:
            raise ValueError("duplicate price month")
        months[m.year, m.month] = paired(list(w["cities"].values()), "L", "A")["net"]
    if len(months) != 24:
        raise ValueError("incomplete paired February and March")
    result["randomization"] = {
        tag: permutation(
            months, holidays, [y for y in range(2014, 2026) if y != excluded]
        )
        for tag, excluded in (("all", None), ("outside", 2023))
    }
    return result


def accepted(result):
    for period in ("all", "recent"):
        z = result[period]
        for pair in ("S-A", "S-N", "J-W"):
            if z["pairs"][pair]["net"] <= 0 or z["pairs"][pair]["mae_delta_pp"] > 1e-10:
                return False
    full = result["all"]
    return (
        min(full["pairs"]["S-" + k]["net"] for k in CONTROLS) > 0
        and min(full["audit"][k] for k in ("outside", "drop_year")) > 0
        and result["unique"]["net"] > 0
        and max(v["fraction"] for v in result["randomization"].values()) <= 0.05
        and min(v["S-A"]["hit_delta_pp"][0] for v in full["intervals"].values()) > 0
    )
