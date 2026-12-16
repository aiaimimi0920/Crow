"""Learn sign cells only from settled other-city outcomes; bound hindsight separately."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_monthly import select
from .city_reversal_metrics import paired

ARMS = "NBDPRSTL"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])
SOURCES = ("boc", "gj", "monthly")


def match(cell):
    n, v, m, q = cell
    return {"B": cell, "P": (n, m, q), "R": (n, v, q), "S": (v * n, m * n, q * n)}


def decisions(history, at, city, src, cell):
    keys = match(cell)
    counts = {a: Counter() for a in "BPRSTL"}
    for settled, origin, other, source, prior, delta in history:
        if settled >= at or other == city:
            continue
        for arm, key in keys.items():
            if prior[arm] == key:
                counts[arm][origin] += delta
                if arm == "B":
                    counts["L" if src == source else "T"][origin] += delta
    flags = {
        a: sum(c.values()) > max(0, max(c.values(), default=0))
        for a, c in counts.items()
    }
    flags["D"] = sum(counts["B"].values()) > 0
    return flags


def replay(windows, clock, book, ids, train):
    own, monthly, weekly = book
    out = []
    history = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        cur = select(monthly, t, at, 2)
        src = "gj" if t[:7] >= "2022-01" else "boc"
        week = weekly.get(t[:7], {}).get(src, {})
        cells = {}
        pending = []
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            s = direction(n)
            if not s or (k not in cur and k not in week):
                cells[k] = project(c, dict.fromkeys(ARMS, n))
                continue
            ticks = prices(own, m, k, 3, at)
            source = "monthly" if k in cur else src
            v = cur[k]["yoy"] if k in cur else week[k][0]
            key = (
                s,
                direction(v),
                direction(ticks[-1] - 1000),
                direction(prod(ticks) - 10**9),
            )
            flags = decisions(history, at, k, source, key)
            p = {a: -n / 2 if flags.get(a) else n for a in ARMS}
            delta = -s * c["observed_sign"]
            cells[k] = {**project(c, p), "cell": key, "source": source, "gain": delta}
            pending.append((info["label_ready"], t, k, source, match(key), delta))
        history.extend(pending)
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    cells = {}
    changes = []
    for w in rows:
        for k, c in w["cities"].items():
            if "cell" not in c:
                continue
            src = c["source"]
            by[src].append(c)
            key = "/".join(map(str, c["cell"]))
            g = cells.setdefault(key, {}).setdefault(src, [0, 0])
            g[0] += 1
            g[1] += c["gain"]
            if c["forecast_sign"]["N"] != c["forecast_sign"]["B"]:
                changes.append([w["origin"][:7], k, src, c["gain"]])
    return {
        "by": {k: paired(cs, "B", "N") for k, cs in by.items()},
        "cells": cells,
        "changes": changes,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "PRSTL":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    for src in SOURCES:
        checks[src] = g["audit"]["by"][src]["net"] > 0
    return {}


def ceiling(vectors):
    # For each optional cell, keep all nondominated joint gain vectors.
    frontier = {(0,) * 6}
    for v in vectors:
        if len(v) != 6:
            raise ValueError("two schedules and three sources required")
        options = frontier | {
            tuple(a + b for a, b in zip(u, v, strict=True)) for u in frontier
        }
        frontier = set()
        for u in sorted(options, key=sum, reverse=True):
            if not any(
                all(a >= b for a, b in zip(w, u, strict=True)) for w in frontier
            ):
                frontier.add(u)
    return {
        "cells": len(vectors),
        "initial": max(sum(v[:3]) for v in frontier),
        "revision": max(sum(v[3:]) for v in frontier),
        "total": max(map(sum, frontier)),
        "worst_column": max(map(min, frontier)),
        "column_max": [max(col) for col in zip(*frontier, strict=True)],
    }


def hindsight(results):
    panels = [
        results[s]["results"]["joint"]["all"]["audit"]["cells"]
        for s in ("initial", "revision")
    ]
    vectors = []
    common = []
    for key in sorted(set().union(*panels)):
        cols = [p.get(key, {}).get(src, [0, 0]) for p in panels for src in SOURCES]
        v = tuple(net for _, net in cols)
        vectors.append(v)
        if all(n for n, _ in cols):
            common.append(v)
    return {"any": ceiling(vectors), "common": ceiling(common)}
