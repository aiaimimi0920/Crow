"""Check whether fresh cross-city rank movement backs a newly reversed call."""

from collections import defaultdict
from datetime import date
from math import prod
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_churn import switches
from .city_reversal_metrics import paired

ARMS = "NBDLVFAP"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def compare(a, b):
    return int(a > b) - int(a < b)


def tape(cal, ids, w):
    m = date.fromisoformat(w["reference_month"] + "-01")
    if add_months(m, -6) < min(cal):
        return None
    values = {k: prices(cal, m, k, 7, w["issued_on"]) for k in ids}
    return [
        (
            {k: prod(x[-h - 1 : -1]) for k, x in values.items()},
            {k: prod(x[-h:]) for k, x in values.items()},
        )
        for h in (1, 3, 6)
    ]


def movement(pairs, k, peers, s):
    if pairs is None:
        return None

    def rank(row):
        return sum(compare(row[k], row[j]) for j in peers)

    return s * median(compare(rank(b), rank(a)) for a, b in pairs)


def decide(n, robust, rank, level, sham):
    tests = {
        "D": robust,
        "B": robust and rank != 1,
        "L": robust and rank == -1,
        "V": rank == -1,
        "F": robust or rank == -1,
        "A": robust and level != 1,
        "P": robust and sham != 1,
    }
    return {"N": n, **{a: -n / 2 if q else n for a, q in tests.items()}}


def replay(windows, clock, book, ids, train):
    releases, cal = book
    adjacent = {}
    for group in set(ids.values()):
        same = sorted(k for k in ids if ids[k] == group)
        adjacent.update(zip(same, same[1:] + same[:1], strict=True))
    rows = []
    for w, old, now in switches(windows, releases, ids):
        pairs = tape(cal, ids, clock[w["origin"]])
        cells = {}
        for k, c in w["cities"].items():
            s = now[k]
            n = c["forecast_pct"]["N"]
            p = dict.fromkeys(ARMS, n)
            bucket = None
            if s * old[k] < 0:
                peers = [j for j in ids if ids[j] != ids[k]]
                changes = [s * (now[j] - old[j]) for j in peers]
                robust = sum(changes) <= min([0, *changes])
                rank = movement(pairs, k, peers, s)
                sham = movement(pairs, adjacent[k], peers, s)
                level = (
                    s * median(compare(b[k], a[k]) for a, b in pairs) if pairs else None
                )
                p = decide(n, robust, rank, level, sham)
                if robust:
                    bucket = {1: "support", -1: "against", 0: "mixed", None: "missing"}[
                        rank
                    ]
            cells[k] = {**project(c, p), "bucket": bucket}
        rows.append({"origin": w["origin"], "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    expected = 0
    events = []
    for w in rows:
        bins = defaultdict(list)
        for k, c in w["cities"].items():
            tag = c.get("bucket")
            if not tag:
                continue
            by[tag].append(c)
            if tag != "missing":
                bins[c["forecast_sign"]["N"]].append(c)
            if tag == "support":
                events.append(
                    [w["origin"], k, c["forecast_sign"]["N"], c["observed_sign"]]
                )
        for batch in bins.values():
            count = sum(c["bucket"] == "support" for c in batch)
            expected += count * paired(batch, "N", "D")["net"] / len(batch)
    return {
        "buckets": {tag: paired(cs, "D", "N") for tag, cs in by.items()},
        "random_over_D": expected,
        "events": events,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in ARMS[3:]:
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    checks["selection"] = g["pairs"]["B-D"]["net"] > g["audit"]["random_over_D"] + 1e-10
    return {}
