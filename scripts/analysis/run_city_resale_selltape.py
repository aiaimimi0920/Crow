"""Test one preregistered signal against A under the existing publication clock."""

from . import city_resale_selltape as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dealtime-20261216-v1.json"
PARENT_SHA = "31b9a6a830b0ddbf91df0b552a9f5cfce8d43edb05c666f39e47c2273d2de4f6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SELLTAPE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "11ddbcf0a7896259cd3ac001fa94dd9655c2c2030e02d85f5311b5f3c120a922"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    signals, stamp = model.prepare()
    doc["sources"][model.FILE] = model.DIGEST
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review real availability")
        z = results[stage] = score(g, model.run_panel(g, signals), cal)
        for tag in z["signal"]:
            s = z["results"][tag]["all"]["scores"]
            z["checks"]["extra_" + tag] = all(
                s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_selltape"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        signals=signals,
        first_retrieval=stamp,
    )
    return out


if __name__ == "__main__":
    run(build)
