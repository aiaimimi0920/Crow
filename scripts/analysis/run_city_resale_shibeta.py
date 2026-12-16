"""Test one preregistered signal against A under the existing publication clock."""

from . import city_resale_fanbrake as base
from . import city_resale_shibeta as model
from .city_fold_harness import run
from .city_resale_shibor import sources as rates
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-shibor-20261216-v1.json"
PARENT_SHA = "b2d14ff4aaadbead8cd45f695c44c076df300ea3e81e5c362f437770a349ad44"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SHIBETA_PROTOCOL_20261216.md"
PROTOCOL_SHA = "99149b9e02a147300780ab5acbf477912e16bd9759784c76221c3dfc25ebc8ec"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    prices, stamp = rates()
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("real retrieval clock")
        tape = model.replay(
            g, cal, stage, doc["publication_proxy"][stage]["rows"], prices
        )
        z = results[stage] = score(g, tape, cal)
        z["loss"] = base.loss(g, tape)
        for tag in z["signal"]:
            outside = z["signal"][tag]["drop_discovery"] = model.outside(
                z["audit"][tag]
            )
            s = z["results"][tag]["all"]["scores"]
            z["checks"]["extra_" + tag] = (
                all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
                and outside["net"] > 0
                and outside["delta"] <= 0
                and z["loss"][tag]["passed"]
            )
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_shibeta")
    out.update(
        post_hoc=True,
        independent_city_verified=False,
    )
    return out


if __name__ == "__main__":
    run(build)
