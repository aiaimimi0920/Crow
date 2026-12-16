"""Propagate only evidence available in the first forecast of the same target."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction

from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_carryimpulse import impulse
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def early(current, previous, votes):
    old = direction(previous)
    if direction(current) * old != -1:
        return current, current
    support = votes and all(v == old for v in votes[:3])
    return (previous if support else current), previous


def relay(d, raw, first, blind, ticks):
    side = direction(d)
    f = dict.fromkeys(ARMS, d)
    f["N"] = raw
    resale, new = [(v - 1000) * side > 0 for v in ticks]
    both = resale and new
    if direction(blind) * side == -1 and not both:
        f["R"] = blind
    if first is None:
        return f, None
    if not side or side == direction(first):
        return f, "agreed" if side else "zero"
    f["C"] = first
    if not resale:
        f["Y"] = first
    if not new:
        f["P"] = first
    if not both:
        f.update(B=first, H=-side * min(abs(d), abs(first)))
    return f, "rejected" if both else "retained"


def replay(windows, clock, book, ids, train):
    data, (pair, records) = book
    stage, seq, panels = data
    revision = stage == "revision"
    prior = panels["simple" if windows is panels["current"] else "joint"]
    starts = prior if revision else windows
    previous = {}
    out = []
    rows = trend.replay(windows, clock, (data, pair), ids, train)
    for w, initial, stamp in zip(rows, starts, seq["initial"], strict=True):
        t = w["origin"]
        now = clock[t]
        if (
            initial["origin"] != t
            or stamp["origin"] != t
            or (revision and stamp["issued_on"] >= now["issued_on"])
        ):
            raise ValueError("unmatched initial forecast")
        m = date.fromisoformat(now["reference_month"] + "-01")
        votes, dates = impulse(records, stamp)
        if not dates or dates[1] != stamp["reference_month"]:
            votes = None
        base = {k: c["forecast_pct"]["N"] for k, c in initial["cities"].items()}
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["B"]
            a, b = early(base[k], previous.get(k, 0), votes)
            tag = None
            if revision:
                ticks = [prices(cal, m, k, 1, now["issued_on"])[0] for cal in pair]
                p, tag = relay(
                    d,
                    f["N"],
                    a if a != base[k] else None,
                    b if b != base[k] else 0,
                    ticks,
                )
            else:
                p = dict.fromkeys(ARMS, a)
                p.update(N=f["N"], D=d, R=b)
            cells[k] = {
                **project(c, p),
                "year_end": now["reference_month"],
                "flow_path": tag,
                "first_flow": a,
            }
        previous = base
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    paths = defaultdict(list)
    cross = Counter()
    expectation = Fraction()
    for w in rows:
        pool = []
        for c in w["cities"].values():
            tag = c.get("flow_path")
            if not tag:
                continue
            signs = c["forecast_sign"]
            paths[tag].append(c)
            paths["held" if signs["D"] != signs["N"] else "unchanged"].append(c)
            y = c["observed_sign"]
            cross[f"{int(direction(c['first_flow']) == y)}{int(signs['B'] == y)}"] += 1
            if tag in ("retained", "rejected"):
                pool.append(c)
        if pool:
            n = sum(c["flow_path"] == "retained" for c in pool)
            expectation += Fraction(n * paired(pool, "C", "D")["net"], len(pool))
    return {
        **yearly.audit(rows),
        "cross": dict(cross),
        "expected": str(expectation),
        "paths": {k: {a: paired(cs, a, "D") for a in "BC"} for k, cs in paths.items()},
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    z = stats["joint"]["all"]
    diff = z["pairs"]["B-D"]
    checks["relay_net"] = diff["net"] > 0 and diff["mae_delta_pp"] <= 0
    return {}


def verify(result):
    revision = result["revision"]
    for group in ("results", "transfer"):
        for name, stats in revision[group].items():
            for period in ("all", "recent"):
                z = stats[period]
                a = result["initial"][group][name][period]["pairs"]["B-D"]
                if sum(z["audit"]["cross"].values()) != a["gained"] + a["lost"]:
                    raise ValueError("unmatched funding actions")
    z = revision["results"]["joint"]["all"]
    revision["checks"]["relay_selection"] = z["pairs"]["B-C"]["net"] > 0 and z["pairs"][
        "B-D"
    ]["net"] > Fraction(z["audit"]["expected"])
