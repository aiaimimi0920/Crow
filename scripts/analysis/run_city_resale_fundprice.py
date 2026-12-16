"""Replay locked public-clock warnings; no change to issued forecasts."""

from . import city_resale_fundprice as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

WEDGE = "city-resale-creditwedge-20261215-v1.json"

PARENT = "city-resale-fundfill-20261216-v1.json"
PARENT_SHA = "bf1194b89f5c23404f88d002deedae17b5449b1dcdc89ea6471d2b929b682a00"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDPRICE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "b730383b1b3fc2da2cded80890d0a7ff22b2414a5f1e645231e6681b96a1afe5"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    rates = read(doc, WEDGE)
    parent = doc["publication_proxy"]
    results = {}
    for stage, g in panel.items():
        quotes = model.clock(g, rates[stage])
        first = parent[stage]
        for mode, ref in (
            ("public", first),
            ("delay", first["delay"]),
            ("bounded", first["bounded"]),
        ):
            tape = model.replay(g, ref, quotes)
            q = score(g, tape, cal)
            model.diagnose(q)
            if mode == "public":
                z = results[stage] = q
                z["loss"] = loss(g, tape)
                z["rates"] = quotes
            else:
                z[mode] = q
        z["checks"]["local"] = z["loss"]["primary"]["passed"] and all(
            z["periods"]["P"][k]["net"] > 0 for k in ("early", "late", "clean")
        )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundprice"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
