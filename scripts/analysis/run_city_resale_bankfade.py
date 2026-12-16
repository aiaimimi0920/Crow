"""Evaluate bullish-call corrections and rank-matched outcome contrasts separately."""

from . import city_resale_bankfade as model
from .city_fold_harness import run
from .city_resale_tailturn import summarize
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankedge-20261216-v1.json"
PARENT_SHA = "7da5488e1dbe32d1edfe23717644245b298d5924c72d4857a43b8a6c64273921"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKFADE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "c960e7827272e6998090cc80e94f1b1cddabd7d24179e37e9e224f27bd0edbba"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(g, doc["publication_proxy"][stage]["intervals"])
        z = results[stage] = score(g, tape, cal)
        z["match"] = {w["origin"]: w["match"] for w in tape}
        z["mechanism"] = model.mechanism(tape)
        if stage == "revision":
            z["checks"]["mechanism"] = all(
                not q["empty"] and min(q["ci"][0][0], q["ci"][0][3], -q["ci"][1][4]) > 0
                for a in ("weak_LL", "weak_HH")
                for q in z["mechanism"][a].values()
            )
        for name, q in z["signal"].items():
            rows = z["audit"][name]["ledger"]
            ex = q["excluded"] = summarize(
                [r for r in rows if r["origin"][:4] not in ("2017", "2018")], "P"
            )
            s = z["results"][name]["all"]["scores"]
            z["checks"]["extra_" + name] = (
                all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
                and min(ex["net"], ex["adverse"]) > 0
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankfade"
    )
    out.update(
        earliest_bank_retrieval=doc["earliest_bank_retrieval"],
        independent_city_verified=False,
        post_hoc=True,
    )
    return out


if __name__ == "__main__":
    run(build)
