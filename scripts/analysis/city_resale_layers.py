"""Audit adjacent directional decisions and test reversals using disjoint outcomes."""

from collections import defaultdict
from fractions import Fraction
from itertools import pairwise

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_identity import histories
from .city_resale_overlay import LAYERS
from .city_reversal_metrics import paired
from .run_city_cycle_stress import join

ARMS = "NBDLVFA"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])
EDGES = tuple(pairwise(LAYERS))


def path(p):
    seq = "UN" if set(p) == {"U", "N"} else LAYERS
    signs = {a: direction(p[a]) for a in seq}
    if len(set(map(bool, signs.values()))) != 1:
        raise ValueError("coverage changed within path")
    return "".join(b for a, b in pairwise(seq) if signs[a] != signs[b])


def recent(events, gap, weighted=False):
    selected = []
    last = None
    for i, total, count in reversed(events):
        if last is None or last - i >= gap:
            selected.append(total if weighted else Fraction(total, count))
            last = i
            if len(selected) == 6:
                break
    return selected


def weak(values, drop=True):
    return len(values) >= 3 and sum(values) < (min(values) if drop else 0)


def decisions(n, events, pooled):
    v = recent(events, 6)
    flags = {
        "B": weak(v),
        "D": weak(v, False),
        "L": weak(recent(events, 1)),
        "V": weak(recent(events, 6, True)),
        "F": weak(recent(pooled, 6)),
        "A": True,
    }
    return {"N": n, **{a: -n / 2 if q else n for a, q in flags.items()}}


def settle(history, ids, train, i, w):
    by = defaultdict(list)
    for k, c in w["cities"].items():
        if ids[k] not in train or not c["route"]:
            continue
        s = c["forecast_sign"]["N"]
        for target in set(ids.values()) - {ids[k]}:
            for d in (s, 0):
                by[target, c["route"][-1], d].append(s * c["observed_sign"])
    for key, v in by.items():
        history[key].append((i, sum(v), len(v)))


def replay(windows, clock, book, ids, train):
    history = defaultdict(list)
    rows = []
    cursor = 0
    schedule = [clock[w["origin"]] for w in windows]
    for w, h in zip(windows, histories(schedule), strict=True):
        while cursor < h:
            settle(history, ids, train, cursor, rows[cursor])
            cursor += 1
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            r = path(f)
            n = f["N"]
            p = dict.fromkeys(ARMS, n)
            if r:
                key = (ids[k], r[-1])
                p = decisions(n, history[(*key, direction(n))], history[(*key, 0)])
            cells[k] = {**project(c, p), "route": r}
        rows.append({"origin": w["origin"], "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    for w in rows:
        for c in w["cities"].values():
            if c.get("route"):
                by[c["route"][-1]].append(c)
    return {a: {b: paired(cs, b, "N") for b in ARMS[1:]} for a, cs in by.items()}


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in ARMS[3:]:
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    return {}


def ledger(rows):
    stats = summarize(rows, tuple(b + "-" + a for a, b in EDGES) + ("N-U",))
    changes = defaultdict(list)
    routes = defaultdict(list)
    for i, w in enumerate(rows):
        for c in w["cities"].values():
            r = path(c["forecast_pct"])
            routes[r or "unchanged"].append(c)
            for a, b in EDGES:
                if b in r:
                    changes[b].append((i, c, r[-1] == b))
    result = {}
    for a, b in EDGES:
        net = [0] * len(rows)
        last = []
        other = []
        for i, c, final in changes[b]:
            (last if final else other).append(c)
            net[i] += c["observed_sign"] * c["forecast_sign"][b]
        total = sum(net)
        if total != stats["pairs"][b + "-" + a]["net"]:
            raise ValueError("invalid edge accounting")
        result[b] = {
            "last": paired(last, b, a),
            "overridden": paired(other, b, a),
            "drop_month": total - max(net),
            "drop_six": total - max(sum(net[i : i + 6]) for i in range(len(rows) - 5)),
            "months": {w["origin"]: net[i] for i, w in enumerate(rows) if net[i]},
        }
    if (
        sum(stats["pairs"][b + "-" + a]["net"] for a, b in EDGES)
        != stats["pairs"]["N-U"]["net"]
    ):
        raise ValueError("invalid cumulative attribution")
    return {
        "edges": result,
        "paths": {k: paired(v, "N", "U") for k, v in routes.items()},
        **{k: stats[k] for k in ("scores", "pairs", "by_truth", "intervals")},
    }


def trace(proxy, stage):
    panels = {
        "joint": join(proxy, stage),
        **{k: proxy[k][stage]["windows"] for k in ("primary", "external")},
    }
    return {
        k: {"all": ledger(rows), "recent": ledger(rows[-70:])}
        for k, rows in panels.items()
    }
