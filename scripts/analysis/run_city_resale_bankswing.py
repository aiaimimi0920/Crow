"""Replay the annual reversal on the same pair ledger."""

from . import city_resale_bankswing as model
from .city_fold_harness import run
from .city_resale_bankwithin import replay
from .run_city_resale_arrival import score
from .run_city_resale_bankwithin import PARENT as QUOTES
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankwithin-20261216-v1.json"
PARENT_SHA = "4a4da4b7c0fa9782fd902abb40c85ce43c24171e767010500a396c3430850a63"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKSWING_PROTOCOL_20261216.md"
PROTOCOL_SHA = "7a80db11dc8c24afdb77ef994c5ad9f579337ab2899f1aef62d8f887882d5cc4"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    quotes = read(doc, QUOTES)
    for stage, g in read(doc, PANEL).items():
        if (
            max(w["issued_on"] for w in g["windows"])
            >= doc["earliest_bank_retrieval"][:10]
        ):
            raise ValueError("review quote clock")
        prior = doc["publication_proxy"][stage]
        tape = replay(
            g, cal, {"initial": 2, "revision": 1}[stage], quotes[stage]["quotes"]
        )
        result = model.replay(g["windows"], tape, prior["corrections"])
        z = results[stage] = score(g, result, cal)
        z["decomposition"] = model.decompose(tape)
        for name, q in z["signal"].items():
            rows = z["audit"][name]["ledger"]
            q["bounds"] = model.bounds(rows, name == "primary")
            v = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = all(
                v["P"]["hits"] > v[a]["hits"] and v["P"]["mae_pp"] <= v[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankswing"
    )
    out.update(
        earliest_bank_retrieval=doc["earliest_bank_retrieval"],
        independent_city_verified=False,
        post_hoc=True,
    )
    return out


if __name__ == "__main__":
    run(build)
