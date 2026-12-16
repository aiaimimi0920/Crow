"""Assess timing separately from selection inside a shrinking majority."""

import numpy as np

from .city_direction_metrics import error, hit, scores
from .city_fold_harness import run
from .city_paired_study import intervals
from .city_resale_peakslide import ARMS, ceiling, replay
from .city_reversal_metrics import paired
from .run_city_resale_bloctest import passes, pressure
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-lagpeak-20261215-v1.json"
PARENT_SHA = "73c1ca875dbcfaae967f600974ab690673f72c05d493358ec42101d1e541abbb"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEAKSLIDE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "1d45bf8fade0cfc7fa826d1c451bc87a8d4d43dcb97764c1f9df43ef1b50a627"


def moved(c, a):
    return c["forecast_sign"][a] != c["forecast_sign"]["J"]


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NLJ" + ARMS},
        "pairs": {a + "-" + b: paired(rows, a, b) for a in ARMS for b in "NLJ"},
        "filter": paired(rows, "F", "P"),
        "added": {a: paired([c for c in rows if moved(c, a)], a, "J") for a in ARMS},
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    days = tuple(w["origin"] for w in seq)
    monthly = {
        a: np.array(
            [[(hit(c, a), error(c, a)) for c in w["cities"].values()] for w in seq]
        ).sum(axis=1)
        for a in "NLJPWF"
    }
    pairs = {a + "-" + b: (a, b) for a in "PWF" for b in "NLJ"}
    deltas = {p: monthly[a] - monthly[b] for p, (a, b) in pairs.items()}
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "limits": {a: ceiling(seq, a) for a in "PWF"},
        "pressure": {p: pressure(seq, a, b) for p, (a, b) in pairs.items()},
        "intervals": intervals(days, deltas, len(seq) * len(members)),
    }
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][k] != prior[tag]["scores"][k] for k in "NLJD"):
            raise ValueError("different anchors")
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[s])
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "leader_checks": {},
            "sync_checks": {},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
                out["leader_checks"][k] = passes(z, "W")
                out["sync_checks"][k] = passes(z, "F")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_peakslide"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        leader_passed=all(all(v["leader_checks"].values()) for v in results.values()),
        sync_passed=all(all(v["sync_checks"].values()) for v in results.values()),
    )
    return final


if __name__ == "__main__":
    run(build)
