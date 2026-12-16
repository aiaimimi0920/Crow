"""Identify the independent survey releases behind upside-only revisions."""

from collections import defaultdict
from datetime import date
from math import prod

from . import city_resale_centres as centres
from . import city_resale_rolloff as trend
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band
from .city_resale_intent import change, lag
from .city_reversal_metrics import paired

ARMS = "NBDRMAOQS"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def faster(seq):
    if len(seq) != 6:
        raise ValueError("expected six monthly ticks")
    return prod(2 * v - 1 for v in seq[3:]) > prod(2 * v + 1 for v in seq[:3])


def upward(p, first, seq):
    d = p["D"]
    out = dict.fromkeys(ARMS, d)
    out.update(N=p["N"], R=p["B"], M=p["M"])
    if d < 0 and p["M"] > 0:
        out["A"] = p["M"]
        if p["B"] > 0:
            out["B"] = p["B"]
            if first:
                out["Q"] = p["B"]
            if faster(seq):
                out["S"] = p["B"]
        else:
            out["O"] = p["M"]
    return out


def replay(windows, clock, book, ids, train):
    _, (pair, surveys, _) = book
    out = []
    seen = set()
    for w in centres.replay(windows, clock, book, ids, train):
        t = w["origin"]
        info = clock[t]
        at = info["issued_on"]
        poll = change(surveys, t, at)
        first = False
        if poll:
            first = poll[0] not in seen
            seen.add(poll[0])
        m = date.fromisoformat(info["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            seq = prices(pair[0], m, k, 6, at) if poll else []
            p = upward(c["forecast_pct"], first, seq)
            cells[k] = {**project(c, p), "poll": poll}
        out.append({"origin": t, "cities": cells})
    return out


def removal(net):
    affected = defaultdict(int)
    for q, gain in net.items():
        affected[q] += gain
        affected[lag(q, 4)] += gain
    total = sum(net.values())
    return {q: total - v for q, v in affected.items()}


def audit(rows):
    by = defaultdict(list)
    batches = defaultdict(list)
    pool = defaultdict(lambda: defaultdict(list))
    last = {}
    events = []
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
            if p["D"] == p["A"]:
                continue
            q, kind, _, _ = c["poll"]
            picked = p["B"] > 0
            pool[q][t].append((picked, c["observed_sign"]))
            if not picked:
                continue
            events.append([t, k, q, c["observed_sign"], p["Q"] > 0, p["S"] > 0])
            batches[q].append(c)
            by[kind].append(c)
            by["offset_" + str((int(t[5:7]) - 1) % 6)].append(c)
            if k not in last or i - last[k] >= 6:
                last[k] = i
                by["spaced"].append(c)
    reports = {
        q: {**paired(batches[q], "B", "D"), **centres.random_pick(group)}
        for q, group in pool.items()
    }
    for z in reports.values():
        if z["actual"] != z["net"]:
            raise ValueError("unmatched upward corrections")
    return {
        "reports": reports,
        "events": events,
        "drop_one": removal({q: z["net"] for q, z in reports.items()}),
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        audit = g["all"]["audit"]
        slices = audit["slices"]

        def gain(z):
            return z["B"]["net"] - z["D"]["net"] if z else 0

        checks[name + "_all_offsets"] = all(
            gain(slices.get("offset_" + str(i))) >= 0 for i in range(6)
        )
        checks[name + "_drop"] = min(audit["drop_one"].values(), default=0) > 0
        checks[name + "_new"] = gain(slices.get("spending")) > 0
        checks[name + "_recent_vs_D"] = g["recent"]["pairs"]["B-D"]["net"] > 0
        checks[name + "_vs_random"] = (
            sum(z["actual"] - z["expected"] for z in audit["reports"].values()) > 0
        )
    return {}
