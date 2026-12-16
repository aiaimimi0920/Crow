"""Evaluate without conditioning on a bank or using a bank quote to decide."""

from . import city_resale_bankfree as model
from .city_direction_metrics import scores
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_bankjudge import PARENT as POOL
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankjudge-20261216-v1.json"
PARENT_SHA = "d13f182999b5e88c67efab3a7475fa334ebc3d40878ed6feffe55f30a6016ad9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKFREE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "e94cb8d0a14965325b53cde2af8b7c5e04d0d21b7497ca0f63b9eb8b81ad23ec"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    pool = read(doc, POOL)
    for stage, g in read(doc, PANEL).items():
        tape, eligible = model.replay(g, cal, {"initial": 2, "revision": 1}[stage])
        prior = doc["publication_proxy"][stage]
        model.compare(tape, prior, pool[stage])
        z = results[stage] = score(g, tape, cal)
        z["plans"] = {w["origin"]: w["plans"] for w in tape if w["full"]}
        for name, q in z["signal"].items():
            keys = sorted(eligible.intersection(g["groups"][name]))
            seq = tape if name == "primary" else tape[19:]
            q.update(model.audit(seq, keys, prior["rows"]), cities=keys)
            if name == "other48":
                cells = [w["cities"][k] for w in seq for k in keys]
                q["subset"] = {a: scores(cells, a) for a in "APBCD"}
            v = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankfree"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
