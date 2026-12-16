"""Identify the source of a reversal at the two consecutive initial calls."""

from collections import defaultdict

from . import city_resale_dualorigin as union
from . import city_resale_majorityshift as previous
from .city_fold_harness import project
from .city_resale_dualvote import snapshot
from .city_reversal_metrics import paired

ARMS = previous.ARMS
PAIRS = previous.PAIRS
extra_checks = previous.extra_checks
verify = previous.verify
CELLS = {(1, 1): "B", (-1, 1): "C", (-1, -1): "Y", (1, -1): "P"}


def decide(f, old, current, side):
    cell = CELLS.get((old * side, current * side))
    if not cell:
        raise ValueError("unclassified local switch")
    p = dict.fromkeys(ARMS, f["B"])
    p.update(D=f["D"], N=f["N"])
    p[cell] = f["N"]
    if old == current:
        p["H"] = f["N"]
    if current == side:
        p["R"] = f["N"]
    return p, cell


def replay(windows, clock, book, ids, train):
    _, (pair, _) = book
    out = []
    prev = {}
    for w in union.replay(windows, clock, book, ids, train):
        t = w["origin"]
        now = snapshot(pair[0], clock[t], ids)
        batch = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            cell = None
            if c["source_pair"]:
                p, cell = decide(f, prev[k][0], now[k][0], c["forecast_sign"]["N"])
            else:
                p = dict.fromkeys(ARMS, f["B"])
                p.update(D=f["D"], N=f["N"])
            batch[k] = {**project(c, p), "cell": cell}
        out.append({"origin": t, "cities": batch})
        prev = now
    return out


def audit(rows):
    by = defaultdict(list)
    for w in rows:
        for c in w["cities"].values():
            if c.get("cell"):
                by[c["cell"]].append(c)
    return {
        **previous.audit(rows),
        "provenance": {
            key: {
                **paired(cells, "A", "D"),
                "months": dict(sorted(months(rows, key).items())),
            }
            for key, cells in by.items()
        },
    }


def months(rows, key):
    result = {}
    for w in rows:
        selected = [c for c in w["cities"].values() if c.get("cell") == key]
        if selected:
            result[w["origin"]] = paired(selected, "A", "D")
    return result
