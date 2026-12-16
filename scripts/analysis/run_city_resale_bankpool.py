"""Replay common-market split priors and isolate the role of the stock ranking."""

from . import city_resale_bankpool as model
from .city_fold_harness import run
from .city_resale_bankmonth import audit
from .run_city_resale_arrival import score
from .run_city_resale_bankmonth import PARENT as FORK
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankmonth-20261216-v1.json"
PARENT_SHA = "f166befe273afeb2dc416b62b03d8a3294ce6c1f0637e98123483cf31284384f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKPOOL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "11e9b2e05011bafcfa525bc02426a3714eb02528b39b1e1401404f7bbabe8f96"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    fork = read(doc, FORK)
    for stage, g in read(doc, PANEL).items():
        if (
            max(w["issued_on"] for w in g["windows"])
            >= doc["earliest_bank_retrieval"][:10]
        ):
            raise ValueError("review quote clock")
        prior = fork[stage]["pairs"]
        tape = model.replay(g, cal, {"initial": 2, "revision": 1}[stage], prior)
        z = results[stage] = score(g, tape, cal)
        z["months"] = {w["origin"]: w["months"] for w in tape}
        z["split"] = {
            name: audit(tape, prior, start, omit, True)
            for name, start, omit in (
                ("all", "", None),
                ("late", "2022-01", None),
                ("others", "2022-01", "北京"),
            )
        }
        z["checks"]["split"] = all(
            not q["empty"] and q["total_ci"][0] > 0
            for v in z["split"].values()
            for q in v["contrasts"].values()
        )
        for name in z["signal"]:
            v = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankpool"
    )
    out.update(
        earliest_bank_retrieval=doc["earliest_bank_retrieval"],
        independent_city_verified=False,
        post_hoc=True,
        frontier={a: model.frontier(results, a) for a in "PC"},
    )
    return out


if __name__ == "__main__":
    run(build)
