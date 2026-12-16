"""One realized monthly step per old six-month call, before changing direction."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_handoff import clocks
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def decide(side, ticks, forecasts):
    if len(ticks) != 3 or len(forecasts) != 3 or side not in (-1, 1):
        raise ValueError("incomplete pace comparison")
    required = [
        prod(1 + Fraction(str(v)) / 100 for v in column)
        for column in zip(*forecasts, strict=True)
    ]
    plain = Fraction(prod(ticks), 1000**3) ** 6
    adverse = Fraction(prod(2 * v - side for v in ticks), 2000**3) ** 6
    early, late = [side * (adverse - v) > 0 for v in required]
    return {
        "B": early and late,
        "A": all(side * (plain - v) > 0 for v in required),
        "C": late,
        "H": early,
        "P": side * (adverse - 1) > 0,
        "R": all(side * (v - 1) < 0 for v in required),
        "Y": True,
    }


def history(seq, issued, m, first):
    keys = [str(add_months(m, i).replace(day=12)) for i in (-3, -2, -1)]
    if keys[0] < first:
        return []
    for t in keys:
        a, b = (seq[tag][t] for tag in ("initial", "revision"))
        if (
            not a["issued_on"] < b["issued_on"] < issued
            or b["reference_month"] >= t[:7]
        ):
            raise ValueError("invalid historical issue order")
    return keys


def panels(windows, data, pair, ids, train):
    stage, seq, other = data
    alternate = other["simple" if windows is other["current"] else "joint"]
    if stage == "initial":
        initial, revision = windows, alternate
    else:
        initial, revision = alternate, windows
    book = (("revision", seq, {"joint": initial, "current": None}), pair)
    schedule = {s: {w["origin"]: w for w in rows} for s, rows in seq.items()}
    revised = trend.replay(revision, schedule["revision"], book, ids, train)
    original = {w["origin"]: w["cities"] for w in initial}
    calls = {}
    for w in revised:
        t = w["origin"]
        calls[t] = {
            k: (original[t][k]["forecast_pct"]["N"], c["forecast_pct"]["B"])
            for k, c in w["cities"].items()
        }
    if list(calls) != list(schedule["revision"]) or list(original) != list(calls):
        raise ValueError("unmatched calendars")
    return calls, schedule


def replay(windows, clock, book, ids, train):
    data, pair = book
    stage, seq, _ = data
    ix = int(stage == "revision")
    previous = clocks(seq, stage)
    calls, schedule = panels(windows, data, pair, ids, train)
    out = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        keys = history(schedule, info["issued_on"], m, next(iter(calls)))
        cells = {}
        for k, c in w["cities"].items():
            d = calls[t][k][ix]
            p = dict.fromkeys(ARMS, d)
            p.update(N=c["forecast_pct"]["N"])
            label = None
            if keys:
                old = calls[previous[t]][k][1 - ix]
                side = direction(old)
                if side * direction(d) == -1:
                    ticks = prices(pair[0], m, k, 3, info["issued_on"])
                    flags = decide(side, ticks, [calls[u][k] for u in keys])
                    label = {
                        (True, True): "both",
                        (True, False): "pace",
                        (False, True): "price",
                        (False, False): "neither",
                    }[flags["B"], flags["P"]]
                    value = side * min(abs(old), abs(d))
                    p.update({a: value for a, flag in flags.items() if flag})
            cells[k] = {
                **project(c, p),
                "year_end": info["reference_month"],
                "comparison": label,
            }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    groups = defaultdict(list)
    for w in rows:
        for c in w["cities"].values():
            if c.get("comparison"):
                groups[c["comparison"]].append(c)
    return {
        **yearly.audit(rows),
        "overlap": {k: paired(cs, "Y", "D") for k, cs in groups.items()},
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    z = stats["joint"]["all"]["pairs"]
    checks["beats_price_and_unconditional"] = all(z["B-" + a]["net"] > 0 for a in "DPY")
    checks["pace_mae"] = z["B-D"]["mae_delta_pp"] <= 0
    return {}
