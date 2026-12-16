"""Evaluate strictly matured within-panel A spread exchanges."""

from . import city_resale_originclock as scoring
from . import city_resale_pathgap as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, evaluate, read
from .run_city_resale_pathvolume import PARENT as LOCAL
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathswap-20261216-v1.json"
PARENT_SHA = "ad7759723fa3d936aaff5b4a0192d1b271ebf717bd436c4835a03f1276da9edb"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHGAP_PROTOCOL_20261216.md"
PROTOCOL_SHA = "bba7f8151a0e864b309b3ed232f4fe31390dffb0d0364c98c3aff6b989131e75"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, local = [read(doc, f) for f in (PANEL, LOCAL)]
    results = {}
    for stage, g in panel.items():
        tape, ledger = model.replay(
            g, local[stage]["forecasts"], cal, 2 if stage == "initial" else 1
        )
        z = results[stage] = evaluate(g, tape, cal, scoring)
        z["ballots"] = ledger
        z["control"] = {
            k: model.control(tape, keys, ledger) for k, keys in g["groups"].items()
        }
        for k in ("primary", "other48", "market16"):
            q = z["control"][k].values()
            p = z["audit"][k]["strict"]["P"]
            ok = (
                sum(r["net"] - r["expected"] for r in q) > 0
                and min(p[x] for x in ("net", "adverse", "drop_year", "spaced")) > 0
                and p["delta"] <= 0
            )
            for scope in ("all", "recent"):
                v = z["results"][k][scope]["scores"]
                ok &= (
                    v["P"]["hits"] > v["A"]["hits"]
                    and v["P"]["mae_pp"] <= v["A"]["mae_pp"]
                )
            z["checks"][k] = z["checks"].get(k, True) and ok
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathgap")
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
