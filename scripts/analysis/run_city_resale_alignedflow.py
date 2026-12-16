"""Audit both schedules without transferring later observations."""

from . import city_resale_alignedflow as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-carryimpulse-20261214-v1.json"
PARENT_SHA = "77f024a14b0713a1fc5af99313b40d5d12f5019decdceef752ba106f663a4b06"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ALIGNEDFLOW_PROTOCOL_20261214.md"
PROTOCOL_SHA = "b186ee1ea393f7e930abd4e73bb7a4b2ad83d8c2898257b6c3fb20a27a2c7841"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "C": "C", "Y": "Y"},
        [
            (pair, peer, records)
            for pair, peer in zip(calendars(doc, books), reversed(books), strict=True)
        ],
    )
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_alignedflow"
    )
    out["shared_observations"] = {}
    for section in ("results", "transfer"):
        for name in result["initial"][section]:
            arms = [
                result[s][section][name]["all"]["audit"]["cases"]
                for s in ("initial", "revision")
            ]
            out["shared_observations"][name] = {
                a: model.reconcile(*arms, a) for a in "CB"
            }
    return out


if __name__ == "__main__":
    run(build)
