"""Reconcile survey interventions within and across two price engines."""

from collections import Counter, defaultdict
from datetime import date

from . import city_resale_backing as demand
from . import city_resale_rolloff as trend
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band
from .city_reversal_metrics import paired
from .run_city_early_cross import cold

ARMS = "NBDFOLJ"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def split(d, f, shadow, local):
    side = direction(d)
    return {
        "D": d,
        "F": f,
        "B": f if side * shadow > 0 else d,
        "O": f if side * shadow < 0 else d,
        "L": f if side * local > 0 else d,
        "J": f if side * local < 0 else d,
    }


def replay(windows, clock, book, ids, train):
    data, (pair, surveys, records, joint) = book
    out = []
    market = data[2]["current"]
    other = {}
    if len(ids) == 52:
        alt = joint[data[0]] if windows is market else market
        shadow = trend.replay(alt, clock, (data, pair), ids, train)
        other = {z["origin"]: z["cities"] for z in shadow}
    baseline = demand.replay(
        windows, clock, (data, (pair, surveys, records)), ids, train
    )
    for w in baseline:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            local = direction(cold(prices(pair[0], m, k, 3, info["issued_on"])))
            alt = other[t][k]["forecast_sign"]["B"] if other else local
            p = split(f["D"], f["B"], alt, local)
            cells[k] = {**project(c, {**p, "N": f["N"]}), "shadow": alt, "local": local}
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    events = []
    last = {}
    for i, w in enumerate(rows):
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = w["cities"]
        for name in trend.periods(t):
            by[name].extend(cs.values())
        for k, c in cs.items():
            by[band(c)].append(c)
            p = c["forecast_sign"]
            if p["D"] == p["F"]:
                continue
            events.append([t, k, p["D"], c["shadow"], c["local"], c["observed_sign"]])
            by[t[:4]].append(c)
            if p["B"] != p["D"] and (k not in last or i - last[k] >= 6):
                last[k] = i
                by["spaced"].append(c)
    return {
        "events": events,
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def reconcile(main, market):
    def index(g):
        rows = g["audit"]["events"]
        events = {(t, k): (d, alt, local, y) for t, k, d, alt, local, y in rows}
        if len(events) != len(rows):
            raise ValueError("duplicate intervention")
        return events

    a, b = index(main), index(market)
    out = defaultdict(Counter)
    for key in sorted(a.keys() | b.keys()):
        if key in a and key in b:
            if a[key] != b[key] or a[key][0] != a[key][1]:
                raise ValueError("inconsistent shared decision")
            tag = "both"
        else:
            tag = "main" if key in a else "market"
            d, alt, _, _ = a[key] if key in a else b[key]
            if d == alt:
                raise ValueError("same prediction but different demand rule")
        d, alt, _, y = a[key] if key in a else b[key]
        for label in [tag, tag + "_" + key[0][:4]]:
            out[label].update(
                n=1,
                gain=int(-d == y) - int(d == y),
                caught_up=int(-d == alt),
                zero=int(alt == 0),
            )
    for group, g in [("main", main), ("market", market)]:

        def net(a, g=g):
            return g["pairs"][a + "-N"]["net"] - g["pairs"]["D-N"]["net"]

        if net("B") != out["both"]["gain"] or net("F") != net("B") + out[group]["gain"]:
            raise ValueError("unreconciled change")
    return {k: dict(z) for k, z in out.items()}


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    g = stats["joint"]["all"]
    checks["beat_F"] = g["pairs"]["B-F"]["net"] > 0
    z = g["audit"]["slices"].get("spaced")
    checks["spaced"] = bool(z and z["B"]["net"] > z["D"]["net"])
    return {
        "matched": {
            period: reconcile(stats["joint"][period], transfer["market52"][period])
            for period in ("all", "recent")
        }
    }
