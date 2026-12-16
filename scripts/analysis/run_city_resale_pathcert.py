"""Replay input certificates; keep assessment of the target path separate."""

from collections import Counter

import numpy as np

from .city_direction_metrics import error, hit, scores
from .city_fold_harness import run
from .city_paired_study import intervals
from .city_resale_pathcert import ARMS, HORIZONS, index, label_audit, replay
from .city_reversal_metrics import paired
from .run_city_resale_bloctest import passes, pressure
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-unitmix-20261215-v1.json"
PARENT_SHA = "a7f34530c8f09e546e5e0faaf3e8a2425512f37299927e88f426d0786d24e8dd"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHCERT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "38b3f0f656e19992093ebee828ae96e037db1d09a3f1ba90568da3f19599540d"


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NLJ" + ARMS},
        "pairs": {a + "-" + b: paired(rows, a, b) for a in ARMS for b in "NLJ"},
        "added": {
            a: paired(
                [c for c in rows if c["forecast_sign"][a] != c["forecast_sign"]["J"]],
                a,
                "J",
            )
            for a in ARMS
        },
    }


def report(tape, members, prior, panels):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    days = tuple(w["origin"] for w in seq)
    monthly = {
        a: np.array(
            [[(hit(c, a), error(c, a)) for c in w["cities"].values()] for w in seq]
        ).sum(axis=1)
        for a in "NLJP"
    }
    deltas = {"P-" + b: monthly["P"] - monthly[b] for b in "NLJ"}
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "pressure": {"P-" + b: pressure(seq, "P", b) for b in "NLJ"},
        "intervals": intervals(days, deltas, len(seq) * len(members)),
    }
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][k] != prior[tag]["scores"][k] for k in "NLJ"):
            raise ValueError("different anchors")
    proofs = [c["evidence"] for w in seq for c in w["cities"].values()]
    z["states"] = dict(Counter(p["state"] for p in proofs))
    z["extra"] = {
        h: sum(
            p["state"] == "ok" and p["monthly"][i] == 0 and p["joint"][i] != 0
            for p in proofs
        )
        for i, h in enumerate(HORIZONS)
    }
    z["target_after_scoring"] = dict(Counter(label_audit(seq, panels)))
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    panels = index(books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], panels)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            z = report(
                tape if k == "primary" else tape[19:], members, g["results"][k], panels
            )
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathcert"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
