"""Replay locked public-clock warnings; no change to issued forecasts."""

from . import city_resale_fundfill as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .city_resale_fundsign import diagnose, replay
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_fundsign import FUNDING
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundsign-20261216-v1.json"
PARENT_SHA = "cfe489476bda1fa99d66293d5b6c5c7760e2724bd0b2f2fd0a4b6dbfea382b7c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDFILL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4f6dcb1a0a25fb77f71b35b91de17c03d7117ec6e737c5a707fe02d83f9ade5d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    notes = model.articles(doc)
    ref = read(doc, FUNDING)
    parent = doc["publication_proxy"]
    records = {
        k: {
            t: model.extend(t, v, notes, k == "bounded")
            for t, v in doc["registrations"].items()
        }
        for k in ("exact", "bounded")
    }
    results = {}
    for stage, g in panel.items():
        for name, book in records.items():
            first = ref[stage]
            old = parent[stage]
            for mode in ("public", "delay"):
                tape = replay(g, book, first if mode == "public" else first[mode])
                q = score(g, tape, cal)
                diagnose(q)
                model.changes(q, old if mode == "public" else old[mode])
                if mode == "public":
                    z = q
                    z["loss"] = loss(g, tape)
                else:
                    z[mode] = q
            z["checks"]["local"] = (
                z["loss"]["primary"]["passed"]
                and z["purged"]["P"]["net"] > 0
                and z["delay"]["audit"]["primary"]["P"]["net"] > 0
            )
            z["checks"]["new_period"] = False
            if name == "exact":
                results[stage] = z
            else:
                results[stage][name] = z
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundfill"
    )
    out.update(post_hoc=True, independent_city_verified=False, registrations=records)
    return out


if __name__ == "__main__":
    run(build)
