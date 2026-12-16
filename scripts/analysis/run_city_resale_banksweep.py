"""Check a common reversal boundary before and after removing discovery periods."""

from . import city_resale_banksweep as model
from .city_fold_harness import run
from .city_resale_banklimit import GROUPS
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-banklimit-20261216-v1.json"
PARENT_SHA = "857abd04dda6bf9f281e73ff65f358ce6dde3fb85bdd40973a310baa27c1a78a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKSWEEP_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4b10a5e69a4231e11e9802d3ca10db2dc4e1aa2e4b1d4e833dd6f7e129c3e6e4"
FADE = "city-resale-bankfade-20261216-v1.json"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    comparisons = read(doc, FADE)
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(
            g, doc["publication_proxy"][stage]["rows"], comparisons[stage]["match"]
        )
        z = results[stage] = score(g, tape, cal)
        pooled = []
        for name in GROUPS:
            rows = z["audit"][name]["ledger"]
            pooled.extend(rows)
            q = z["signal"][name]["stress"] = model.audit(rows)
            s = z["results"][name]["all"]["scores"]
            ok = all(
                s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                for a in "BCD"
            )
            for tag in ("excluded", "separate"):
                r = q[tag]["arms"]["P"]
                ok &= min(r["net"], r["adverse"]) > 0 and r["delta"] <= 0
            z["checks"]["extra_" + name] = ok
        z["pooled"] = model.audit(pooled, True)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_banksweep"
    )
    out.update(
        earliest_bank_retrieval=doc["earliest_bank_retrieval"],
        post_hoc=True,
        independent_city_verified=False,
    )
    return out


if __name__ == "__main__":
    run(build)
