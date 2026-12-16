"""Compare strictly dated funding alerts on consecutive origin calendars."""

from . import city_resale_originclock as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_originpulse import PARENT as TRACE
from .run_city_resale_origintrace import evaluate, inputs, read
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-originpulse-20261216-v1.json"
PARENT_SHA = "d44f77e9a95fdad198b849d9eeae63b7eb3dd307c4b3551fa66bb8154281ad90"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ORIGINCLOCK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "ddca76f264c4194a1509330c7367f085a48b47748e43b335b81255c285d9be50"


def reconcile(results, trace, pulse):
    for k, audit in results["initial"]["audit"].items():
        old = trace["initial"]["audit"][k]["ledger"]
        rows = audit["ledger"]
        funds = pulse["initial"]["audit"][k]["ledger"]
        index = {(r["city"], r["origin"]): r["net"] for r in rows}
        if index != {
            (r["city"], r["origin"]): r["net"] for r in funds if r["kind"] == "fund"
        }:
            raise ValueError("different funding cohort")
        expected = {(r["city"], r["origin"]) for r in old if r["last"] == "U"}
        actual = {(r["city"], r["origin"]) for r in rows if "B" in r["actions"]}
        audit["same_cohort"] = actual == expected
        audit["paired"] = model.paired(rows, results["revision"]["audit"][k]["ledger"])


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    reports = supplies(doc)
    panel, paths, _ = inputs(doc)
    results = {}
    for stage, g in panel.items():
        tape = model.replay(panel, cal, stage, paths, reports)
        z = results[stage] = evaluate(g, tape, cal, model)
        for k in REQUIRED:
            audit = z["audit"][k]
            for p in (audit["P"], audit["strict"]["P"]):
                z["checks"][k] &= (
                    min(p[a] for a in ("net", "drop_year", "spaced", "adverse")) > 0
                    and p["delta"] <= 0
                )
    reconcile(results, read(doc, TRACE), doc["publication_proxy"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_originclock"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
