"""Compare rising and falling city pairs across provinces on the same release."""

import numpy as np

from .city_direction_metrics import error, hit, scores
from .city_fold_harness import run
from .city_paired_study import intervals
from .city_resale_areaflow import attribution
from .city_resale_arearank import ARMS, ranking, replay
from .city_reversal_metrics import paired
from .run_city_resale_areaflow import approved, load
from .run_city_resale_bloctest import pressure
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-areaquarter-20261215-v1.json"
PARENT_SHA = "ca307d046e7a464c4f7f92668325b9bb744c10aeec72398a91b10e99bf869aa0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_AREARANK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "26e360a5e4a29009c379bd7b6248d95c3219518634033c983b7d919ce4c8a948"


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


def report(tape, members, prior, panels):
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
        "attribution": {a: attribution(seq, a) for a in "PWF"},
        "ranking": ranking(seq, panels),
        "pressure": {p: pressure(seq, a, b) for p, (a, b) in pairs.items()},
        "intervals": intervals(days, deltas, len(seq) * len(members)),
    }
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][k] != prior[tag]["scores"][k] for k in "NLJ"):
            raise ValueError("different anchors")
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    series, stamp = load(doc)
    if stamp != doc["areaflow_available_at"]:
        raise ValueError("different receipt")
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape, panels = replay(g, cal, {"initial": 2, "revision": 1}[s], series)
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "extreme_checks": {},
            "first_checks": {},
        }
        for k, members in g["groups"].items():
            z = report(
                tape if k == "primary" else tape[19:], members, g["results"][k], panels
            )
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = approved(z, "P")
                out["extreme_checks"][k] = approved(z, "W")
                out["first_checks"][k] = approved(z, "F")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_arearank"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        extreme_passed=all(all(v["extreme_checks"].values()) for v in results.values()),
        first_passed=all(all(v["first_checks"].values()) for v in results.values()),
    )
    return final


if __name__ == "__main__":
    run(build)
