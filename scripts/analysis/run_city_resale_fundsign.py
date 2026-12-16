"""Replay locked public-clock warnings; no change to issued forecasts."""

from . import city_resale_fundsign as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_bjhalf import PRIOR, articles
from .run_city_resale_flatfill import sources
from .run_city_resale_fundbrake import PARENT as FUNDING
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundbrake-20261216-v1.json"
PARENT_SHA = "774f65d48fe8c0c92f493ec71b7a69e15c1f895722ac1d989751393262d5dd1e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDSIGN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "95793770676617ab5a5e2a3db2247d6d657685fd3f812279e236c6d908070ae6"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    old = read(doc, PRIOR)["initial"]["windows"]
    items = articles()
    book = {w["origin"]: model.snapshot(w, items) for w in old}
    ref = read(doc, FUNDING)
    results = {}
    for stage, g in panel.items():
        for mode in ("public", "delay"):
            first = ref[stage]
            tape = model.replay(g, book, first if mode == "public" else first[mode])
            q = score(g, tape, cal)
            model.diagnose(q)
            if mode == "public":
                z = results[stage] = q
                z["loss"] = loss(g, tape)
            else:
                z[mode] = q
        z["checks"]["local"] = (
            z["loss"]["primary"]["passed"]
            and z["purged"]["P"]["net"] > 0
            and z["delay"]["audit"]["primary"]["P"]["net"] > 0
        )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundsign"
    )
    out.update(post_hoc=True, independent_city_verified=False, registrations=book)
    return out


if __name__ == "__main__":
    run(build)
