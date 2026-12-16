"""Separate a fresh revision from an established trend at the next initial call."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import prod
from statistics import mean

from . import city_resale_pacegap as pace
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_handoff import clocks
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def decide(old, history):
    if len(history) != 4 or old not in (-1, 1):
        raise ValueError("invalid turn history")

    def both(rows):
        return all(
            old * (prod(1 + Fraction(str(v)) / 100 for v in column) - 1) < 0
            for column in zip(*rows, strict=True)
        )

    prior = history[:3]
    b = both(prior)
    c = both(history[1:])
    return {
        "B": b,
        "A": both([prior[-1]]),
        "C": c,
        "H": all(both([r]) for r in prior),
        "P": all(
            sum(direction(v) == -old for v in vs) >= 2
            for vs in zip(*prior, strict=True)
        ),
        "R": b and c,
        "Y": True,
    }


def replay(windows, clock, book, ids, train):
    data, pair = book
    stage, seq, pan = data
    calls, schedule = pace.panels(windows, data, pair, ids, train)
    previous = clocks(seq, stage)
    baseline = pan["simple" if windows is pan["current"] else "joint"]
    raw = {w["origin"]: w["cities"] for w in baseline}
    out = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        keys = (
            pace.history(schedule, info["issued_on"], m, next(iter(calls)))
            if stage == "initial"
            else []
        )
        if keys:
            last = str(m.replace(day=12))
            later = pace.history(
                schedule,
                info["issued_on"],
                date.fromisoformat(previous[t]).replace(day=1),
                next(iter(calls)),
            )
            if later != keys[1:] + [last]:
                raise ValueError("non-contiguous pace clocks")
            keys.append(last)
        cells = {}
        for k, c in w["cities"].items():
            d = calls[t][k][int(stage == "revision")]
            p = dict.fromkeys(ARMS, d)
            p.update(N=c["forecast_pct"]["N"])
            mechanism = None
            if keys:
                prev = previous[t]
                prior = calls[prev][k][1]
                side = direction(prior)
                if side * direction(d) == -1:
                    mechanism = (
                        "raw" if prior == raw[prev][k]["forecast_pct"]["N"] else "hold"
                    )
                    flags = decide(side, [calls[u][k] for u in keys])
                    value = side * min(abs(prior), abs(d))
                    p.update({a: value for a, flag in flags.items() if flag})
            cells[k] = {
                **project(c, p),
                "year_end": info["reference_month"],
                "mechanism": mechanism,
            }
        out.append({"origin": t, "cities": cells})
    return out


def selection(strata):
    mixed = []
    expected = Fraction()
    actual = 0
    for (t, s), cs in sorted(strata.items()):
        selected = [c for c in cs if c["forecast_sign"]["B"] == s]
        net = paired(selected, "B", "D")["net"]
        null = Fraction(len(selected) * paired(cs, "Y", "D")["net"], len(cs))
        expected += null
        actual += net
        if 0 < len(selected) < len(cs):
            mixed.append([t, s, len(cs), len(selected), net, str(null)])
    return {"mixed": mixed, "actual": actual, "expected": str(expected)}


def audit(rows):
    by_month = defaultdict(list)
    by_type = defaultdict(list)
    strata = defaultdict(list)
    selected = defaultdict(list)
    for w in rows:
        t = w["origin"]
        for c in w["cities"].values():
            if c.get("mechanism"):
                by_month[t].append(c)
                strata[t, c["forecast_sign"]["Y"]].append(c)
                if c["forecast_sign"]["B"] != c["forecast_sign"]["D"]:
                    selected[t].append(c)
                    by_type[c["mechanism"]].append(c)
    monthly = {t: {a: paired(cs, a, "D") for a in "BY"} for t, cs in by_month.items()}
    drop = sorted(selected, key=lambda t: (-monthly[t]["B"]["net"], t))[:2]
    averages = [monthly[t]["B"]["net"] / len(cs) for t, cs in selected.items()]
    return {
        **yearly.audit(rows),
        "selection": selection(strata),
        "months": monthly,
        "dropped": drop,
        "month_average": mean(averages) if averages else None,
        "mechanisms": {k: paired(cs, "B", "D") for k, cs in by_type.items()},
        "residual": {
            tag: paired(
                [c for w in rows if keep(w["origin"]) for c in w["cities"].values()],
                "B",
                "D",
            )
            for tag, keep in (
                ("years", lambda t: t[:4] not in ("2014", "2021")),
                ("months", lambda t: t not in drop),
            )
        },
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    a = stats["joint"]["all"]["audit"]
    if a["months"]:
        sel = a["selection"]
        checks["excess"] = sel["actual"] > Fraction(sel["expected"])
        checks["monthly"] = (a["month_average"] or 0) > 0
        for key, d in a["residual"].items():
            checks["without_" + key] = d["net"] > 0 and d["mae_delta_pp"] <= 0
    return {}
