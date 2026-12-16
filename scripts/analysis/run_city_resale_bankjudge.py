"""Compare stock ordering with quarter and baseline ordering on fixed eligible pairs."""

from . import city_resale_bankjudge as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_bankpool import FORK
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankpool-20261216-v1.json"
PARENT_SHA = "31e2b51be8ede0bb63e969c9b818e49229c8cbcd75b92d868495feafc110e23f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKJUDGE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "25f371d328977e33400d36614587b029d78157960c9902c31065490ab91c46a3"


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
        prior = doc["publication_proxy"][stage]
        tape = model.replay(
            g, cal, {"initial": 2, "revision": 1}[stage], prior, fork[stage]["pairs"]
        )
        z = results[stage] = score(g, tape, cal)
        z["rates"] = {w["origin"]: w["rates"] for w in tape if w["rates"]}
        for name, q in z["signal"].items():
            seq = tape if name == "primary" else tape[19:]
            q["losses"] = {
                tag: model.losses(
                    [w for w in seq if w["origin"] >= start], g["groups"][name]
                )
                for tag, start in (("all", ""), ("late", "2022-01"))
            }
            z["checks"]["loss_" + name] = all(
                not v["empty"] and min(v["ci"][0]) > 0 for v in q["losses"].values()
            )
            v = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankjudge"
    )
    out.update(
        earliest_bank_retrieval=doc["earliest_bank_retrieval"],
        independent_city_verified=False,
        post_hoc=True,
    )
    return out


if __name__ == "__main__":
    run(build)
