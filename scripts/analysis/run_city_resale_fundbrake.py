"""Replay locked public-clock warnings; no change to issued forecasts."""

from . import city_resale_fundbrake as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bjfunding-20261216-v1.json"
PARENT_SHA = "8fade1448feae553821dd9af3a1f4973a54bc562378799410fe47441f7ed5c09"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDBRAKE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "d1082e7b382c626ce01a8d0e65ab86ea55cfcc5521be20768c930af97e13b2cd"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    ref = doc["publication_proxy"]
    results = {}
    for stage, g in panel.items():
        frames = model.signals(g, cal, stage)
        for key in ("public", "delay"):
            prior = ref[stage] if key == "public" else ref[stage][key]
            tape = model.replay(g, frames, prior)
            q = score(g, tape, cal)
            model.diagnose(q, g, frames, tape)
            if key == "public":
                z = results[stage] = q
                z["loss"] = loss(g, tape)
            else:
                z[key] = q
        z["checks"]["local"] = (
            z["loss"]["primary"]["passed"]
            and z["no_2017"]["P"]["net"] > 0
            and z["delay"]["audit"]["primary"]["P"]["net"] > 0
        )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundbrake"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
