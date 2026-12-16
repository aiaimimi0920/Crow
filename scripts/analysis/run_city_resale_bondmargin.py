"""Score fixed provincial contrasts after producing both forecast panels."""

from . import city_resale_bondmargin as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bondresidual-20261216-v1.json"
PARENT_SHA = "124795d624baf8142f7ca573ed3108a52b7047f23aee0f033863c53afedda421"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BONDMARGIN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "c901ebe9cbfdede0e4ab462cdee6b10f14d8a7a5c35cd87c075fb24490ffe9ad"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        prior = doc["publication_proxy"][stage]
        tape = model.replay(
            g, cal, {"initial": 2, "revision": 1}[stage], prior["corrections"]
        )
        z = results[stage] = score(g, tape, cal)
        groups = {name: z["audit"][name]["ledger"] for name in z["signal"]}
        z["frontier"] = model.frontier(groups)
        for name, q in z["signal"].items():
            q["limits"] = model.limits(groups[name])
            v = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bondmargin"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        earliest_bond_retrieval=doc["earliest_bond_retrieval"],
    )
    return out


if __name__ == "__main__":
    run(build)
