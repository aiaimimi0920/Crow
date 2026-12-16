"""Test one preregistered signal against A under the existing publication clock."""

from . import city_resale_dealtime as model
from .city_fold_harness import run
from .city_resale_sellpair import replay
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-sellpair-20261216-v1.json"
PARENT_SHA = "22ab6e10e84bb0cc8d9c49ef9c19dabac6e4458219722e672cc3af5ba3497807"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEALTIME_PROTOCOL_20261216.md"
PROTOCOL_SHA = "9d9616bc831b4dec3fb93cfcfd2a82de6fcf9e237a38d40764ab67791b6029a7"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    signals, stamp = model.book()
    doc["sources"][model.FILE] = model.DIGEST
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review real availability")
        z = results[stage] = score(g, replay(g, signals), cal)
        for tag in z["signal"]:
            s = z["results"][tag]["all"]["scores"]
            z["checks"]["extra_" + tag] = all(
                s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_dealtime"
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
