"""Evaluate absolute demand headwinds after a robust local price recovery."""

from collections import defaultdict
from datetime import date

from . import city_resale_rolloff as trend
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_backing import select
from .city_resale_ceiling import band
from .city_resale_intent import previous
from .city_resale_netflat import certain
from .city_reversal_metrics import paired

ARMS = "NBDIECLMAP"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def demand(records, surveys, t, at):
    poll, _, cash = select(records, surveys, t, at)
    r = surveys.get(previous(t))
    net = r["net"] if r and r["visible"] < at else None
    return [poll, net, cash]


def actions(s, seq, signal):
    poll, net, cash = signal
    if not s or certain(seq[-3:]) != s or net is None:
        return {}
    if len(seq) != 6:
        raise ValueError("missing half-year price history")
    reverse = certain(seq) == -s
    level = net * s < 0
    flags = {"P": reverse and level}
    if not poll:
        return flags
    i = poll[2] * s < 0
    b = reverse and level and i
    return {
        **flags,
        "B": b,
        "I": reverse and i,
        "E": reverse and level,
        "C": reverse and i and poll[3] * s < 0,
        "L": reverse,
        "M": level and i,
        "A": b and cash * s < 0,
    }


def replay(windows, clock, book, ids, train):
    data, (pair, surveys, records) = book
    out = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        info = clock[t]
        at = info["issued_on"]
        signal = demand(records, surveys, t, at)
        m = date.fromisoformat(info["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            d = c["forecast_pct"]["B"]
            p = dict.fromkeys(ARMS, d)
            p["N"] = c["forecast_pct"]["N"]
            if signal[1] is not None:
                flags = actions(direction(d), prices(pair[0], m, k, 6, at), signal)
                p.update({a: -d / 2 for a, yes in flags.items() if yes})
            cells[k] = {**project(c, p), "signal": signal}
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    timeline = {}
    events = []
    last = {}
    for i, w in enumerate(rows):
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = w["cities"]
        for name in trend.periods(t):
            by[name].extend(cs.values())
        if not t.startswith("2023"):
            by["outside"].extend(cs.values())
        for k, c in cs.items():
            by[band(c)].append(c)
            poll, net, _ = timeline[t] = c["signal"]
            s = c["forecast_sign"]["D"]
            if net is not None:
                by["reported"].append(c)
            if poll and s * poll[2] < 0 and net * s < 0:
                by["headwind"].append(c)
            choices = "".join(
                a for a in ARMS if a not in "ND" and c["forecast_sign"][a] != s
            )
            if choices:
                events.append([t, k, s, c["observed_sign"], choices])
            if "B" in choices:
                if k not in last or i - last[k] >= 6:
                    last[k] = i
                    by["spaced"].append(c)
                by[t[:4]].append(c)
                by["to_down" if s > 0 else "to_up"].append(c)
    return {
        "timeline": timeline,
        "events": events,
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    g = stats["joint"]["all"]
    for tag in ("outside", "spaced"):
        z = g["audit"]["slices"].get(tag)
        checks[tag] = bool(z and z["B"]["net"] > z["D"]["net"])
    for a in "LIEC":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    return {}
