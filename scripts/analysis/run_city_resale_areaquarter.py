"""Isolate stale information in cumulative PBC releases."""

from collections import Counter

import numpy as np

from .city_direction_metrics import error, hit, scores
from .city_fold_harness import run
from .city_paired_study import intervals
from .city_resale_areaquarter import ARMS, attribution, replay
from .city_reversal_metrics import paired
from .run_city_resale_areaflow import approved, load
from .run_city_resale_bloctest import pressure
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-areaflow-20261215-v1.json"
PARENT_SHA = "d7e05f6cdf4ff46932f3ac27b3a34be10822c282682ad23e70222a34a8ad601b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_AREAQUARTER_PROTOCOL_20261215.md"
PROTOCOL_SHA = "cc8779131689a7275d7c620fb280f8227fc6b50f45199c118d8815ff2b3796a5"


def moved(c, a):
    return c["forecast_sign"][a] != c["forecast_sign"]["J"]


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NLJ" + ARMS},
        "pairs": {a + "-" + b: paired(rows, a, b) for a in ARMS for b in "NLJ"},
        "quarter_vs_year": paired(rows, "W", "A"),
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
        "attribution": {a: attribution(seq, a) for a in "PWFA"},
        "states": dict(Counter(w["basis"] for w in seq)),
        "pressure": {p: pressure(seq, a, b) for p, (a, b) in pairs.items()},
        "intervals": intervals(days, deltas, len(seq) * len(members)),
    }
    for tag in ("all", "recent"):
        if (
            any(z[tag]["scores"][k] != prior[tag]["scores"][k] for k in "NLJ")
            or z[tag]["scores"]["D"] != prior[tag]["scores"]["P"]
        ):
            raise ValueError("different anchors")
    return z


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    series, stamp = load(doc)
    if stamp != doc["areaflow_available_at"]:
        raise ValueError("changed retrieval")
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g, series)
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "quarter_checks": {},
            "turn_checks": {},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = approved(z, "P")
                out["quarter_checks"][k] = approved(z, "W")
                out["turn_checks"][k] = approved(z, "F")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_areaquarter"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        quarter_passed=all(all(v["quarter_checks"].values()) for v in results.values()),
        turn_passed=all(all(v["turn_checks"].values()) for v in results.values()),
    )
    return final


if __name__ == "__main__":
    run(build)
