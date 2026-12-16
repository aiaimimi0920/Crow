"""Separate transient rebounds from moves backed by planned housing expenditure."""

from collections import defaultdict
from datetime import date

from . import city_resale_rolloff as trend
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band
from .city_resale_netflat import certain
from .city_reversal_metrics import paired

ARMS = "NBDIELXM"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def table(entries, index):
    surveys = {}
    for r, old in zip(entries, index, strict=True):
        q = r["quarter"]
        if (
            q != old["quarter"]
            or q in surveys
            or r["visible"] < old["published_at"][:10]
        ):
            raise ValueError("unmatched survey calendar")
        shares = old["tenths_pct"]
        surveys[q] = {**r, "net": shares["up"] - shares["down"]}
    return surveys


def previous(t):
    m = date.fromisoformat(t)
    i = m.year * 4 + (m.month - 1) // 3 - 1
    return f"{i // 4}Q{i % 4 + 1}"


def lag(q, steps):
    i = int(q[:4]) * 4 + int(q[-1]) - 1 - steps
    return f"{i // 4}Q{i % 4 + 1}"


def change(surveys, t, at):
    q = previous(t)
    a = surveys.get(q)
    b = surveys.get(lag(q, 4))
    if not a or not b or max(a["visible"], b["visible"]) >= at:
        return None
    if a["type"] != b["type"] or a["intent"] is None or b["intent"] is None:
        return None
    return [q, a["type"], a["intent"] - b["intent"], a["net"] - b["net"]]


def actions(s, local, info):
    if not info or not s:
        return {}
    _, _, plan, net = info
    oppose = local * s < 0
    i = plan * s < 0
    e = net * s < 0
    return {
        "B": oppose and i and e,
        "I": oppose and i,
        "E": oppose and e,
        "L": oppose,
        "X": oppose and i and net * s > 0,
        "M": i and e,
    }


def replay(windows, clock, book, ids, train):
    data, (pair, surveys) = book
    out = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        info = clock[t]
        at = info["issued_on"]
        signal = change(surveys, t, at)
        m = date.fromisoformat(info["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            d = c["forecast_pct"]["B"]
            local = certain(prices(pair[0], m, k, 6, at)) if signal else None
            p = dict.fromkeys(ARMS, d)
            p["N"] = c["forecast_pct"]["N"]
            flags = actions(direction(d), local, signal)
            p.update({a: -d / 2 for a, yes in flags.items() if yes})
            cells[k] = {**project(c, p), "signal": signal}
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    mentions = defaultdict(list)
    timeline = {}
    events = []
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = w["cities"]
        for name in trend.periods(t):
            by[name].extend(cs.values())
        for k, c in cs.items():
            by[band(c)].append(c)
            if not c["signal"]:
                continue
            q, kind, i, e = c["signal"]
            timeline[t] = c["signal"]
            for key in (q, lag(q, 4)):
                mentions[key].append(c)
            for name in ("available", kind, f"{direction(i)}/{direction(e)}"):
                by[name].append(c)
            side = c["forecast_sign"]["D"]
            if side != c["forecast_sign"]["B"]:
                events.append([t, k, side, c["observed_sign"]])
    total = paired(by["available"], "B", "D")["net"]
    return {
        "timeline": timeline,
        "events": events,
        "drop_one": {
            q: total - paired(cs, "B", "D")["net"] for q, cs in mentions.items()
        },
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    g = stats["joint"]["all"]
    audit = g["audit"]
    checks["drop_one"] = min(audit["drop_one"].values(), default=0) > 0
    for kind in ("direct", "spending"):
        z = audit["slices"].get(kind)
        checks[kind] = bool(z and z["B"]["net"] > z["D"]["net"])
    for a in "IEL":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    return {}
