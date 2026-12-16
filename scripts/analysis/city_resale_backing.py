"""Cross-check planned housing purchases against observed supply and demand."""

from collections import defaultdict
from datetime import date

from . import city_resale_rolloff as trend
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band
from .city_resale_demand import confirm
from .city_resale_intent import change
from .city_resale_netflat import certain
from .city_reversal_metrics import paired
from .run_city_buyer_funds import latest

ARMS = "NBDFIPHCV"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def select(records, surveys, t, at):
    poll = change(surveys, t, at)
    r = latest(records, t, at)
    if r and r["observation_month"] >= t[:7]:
        raise ValueError("unclosed sales period")
    return [poll, r["observation_month"] if r else None, confirm(r)["B"]]


def actions(s, seq, signal):
    poll, _, v = signal
    weak = certain(seq[-3:]) != s
    i = bool(poll and poll[2] * s < 0)
    f = v * s < 0
    return {
        "B": weak and i and f,
        "F": weak and f,
        "I": weak and i,
        "P": i and f,
        "H": i and f and certain(seq) * s < 0,
        "C": weak and i and f and poll[3] * s < 0,
        "V": weak and f and poll is not None,
    }


def replay(windows, clock, book, ids, train):
    data, (pair, surveys, records) = book
    out = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        info = clock[t]
        at = info["issued_on"]
        signal = select(records, surveys, t, at)
        m = date.fromisoformat(info["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            d = c["forecast_pct"]["B"]
            seq = prices(pair[0], m, k, 6 if signal[0] else 3, at)
            p = dict.fromkeys(ARMS, d)
            p["N"] = c["forecast_pct"]["N"]
            flags = actions(direction(d), seq, signal)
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
        if t[:4] not in ("2015", "2019", "2020", "2023"):
            by["outside"].extend(cs.values())
        for k, c in cs.items():
            by[band(c)].append(c)
            poll, _, v = timeline[t] = c["signal"]
            if poll and v:
                by["both"].append(c)
            s = c["forecast_sign"]["D"]
            if s == c["forecast_sign"]["B"]:
                continue
            spaced = k not in last or i - last[k] >= 6
            if spaced:
                last[k] = i
                by["spaced"].append(c)
            by[t[:4]].append(c)
            by["to_down" if s > 0 else "to_up"].append(c)
            events.append([t, k, s, c["observed_sign"], spaced])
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
    for a in "FIVPH":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    return {}
