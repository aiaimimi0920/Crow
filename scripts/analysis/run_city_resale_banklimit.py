"""Run strictly matured threshold training, with separate retrospective bounds."""

from . import city_resale_banklimit as model
from .city_fold_harness import run
from .city_resale_tailturn import summarize
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankfade-20261216-v1.json"
PARENT_SHA = "1cbdf81faaae3e0fdafca1560f7e7e91d175fa9418f3d21af2c4f38bb33c69f2"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKLIMIT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "ae83ec54cc62b11c7f04961f4b4c1629bbc689213bd87e0de4a7cc92605f3a1c"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(
            g,
            cal,
            2 if stage == "initial" else 1,
            doc["publication_proxy"][stage]["rows"],
        )
        z = results[stage] = score(g, tape, cal)
        z["models"] = {w["origin"]: w["models"] for w in tape if w["models"]}
        for name, q in z["signal"].items():
            rows = z["audit"][name]["ledger"]
            q["ceiling"] = {
                gain: model.hindsight(rows, gain) for gain in ("net", "adverse")
            }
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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_banklimit"
    )
    out.update(
        earliest_bank_retrieval=doc["earliest_bank_retrieval"],
        unit=model.UNIT,
        independent_city_verified=False,
        post_hoc=True,
    )
    return out


if __name__ == "__main__":
    run(build)
