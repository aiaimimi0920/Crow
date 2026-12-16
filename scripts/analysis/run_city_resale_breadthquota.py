"""Changes in breadth and hindsight-only one-sided counting bounds."""

import numpy as np

from .city_direction_metrics import error, hit
from .city_fold_harness import run
from .city_paired_study import intervals
from .city_resale_breadthquota import POOLS, diagnose, replay
from .run_city_resale_bloctest import passes, pressure
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pathcert import summary
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-ordinalinversion-20261215-v1.json"
PARENT_SHA = "ea08f1ae240a15d20b9c679ebb9e048a09abb89c17ef964f9527a348c69a3452"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BREADTHQUOTA_PROTOCOL_20261215.md"
PROTOCOL_SHA = "1ba4205e54ba41fdafaebcd960e994db24c13f1d01101d792ee84977faf9adaa"


def report(tape, members, prior):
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
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage])
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        out["counts"] = {k: diagnose(tape[19:], g["groups"], k) for k in POOLS}
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                ok = passes(z, "P")
                if k in POOLS:
                    counts = out["counts"][k]
                    for period in ("all", "recent"):
                        miss = counts[period]["miss"]
                        ok = ok and miss["J"] - miss["P"] >= int(period == "all")
                out["checks"][k] = ok
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_breadthquota"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
