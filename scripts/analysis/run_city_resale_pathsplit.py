"""Test whether predicting joint declines before ranking adds useful information."""

from . import city_resale_originclock as scoring
from . import city_resale_pathsplit as model
from .city_fold_harness import run
from .city_resale_pathquota import folds
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathgap-20261216-v1.json"
PARENT_SHA = "c5192fb1b9734a4f5a0a462e86d22c024e972472d5bd459732874896d1f8f53b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHSPLIT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "7650309c2b08256addc5809cbe1472f93835429a0a76b7099437d542ff6eb3d5"


def gates(z, k):
    for scope in ("all", "recent"):
        scores = z["results"][k][scope]["scores"]
        if (
            scores["P"]["hits"] <= scores["A"]["hits"]
            or scores["P"]["mae_pp"] > scores["A"]["mae_pp"]
        ):
            return False
    p = z["audit"][k]["strict"]["P"]
    report = z["risk"][k]["all"]
    b = report["brier"]
    return (
        min(p[a] for a in ("net", "adverse", "spaced", "drop_year")) > 0
        and p["delta"] <= 0
        and b["P"] is not None
        and b["P"] < min(b[a] for a in "BCD")
        and b["q"] < report["constant"]["q"]
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(g, cal, 2 if stage == "initial" else 1)
        z = results[stage] = evaluate(g, tape, cal, scoring)
        plans = folds(g["groups"])
        z["forecasts"] = [
            {k: w[k] for k in ("origin", "last", "rows", "fits")} for w in tape
        ]
        z["risk"] = {
            k: {
                tag: model.losses(seq, ids, plans)
                for tag, seq in (("all", tape), ("recent", tape[-70:]))
            }
            for k, ids in g["groups"].items()
        }
        for k in ("primary", "other48", "market16"):
            z["checks"][k] = z["checks"].get(k, True) and gates(z, k)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathsplit"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
