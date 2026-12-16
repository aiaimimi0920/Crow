"""Check local speed transfers from the same press sources, outside Beijing."""

from . import city_resale_fundmap as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .city_resale_fundtext import articles
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundwait-20261216-v1.json"
PARENT_SHA = "3b5cd8fc0ef536a02bce36016951d741220b41c0b93522c96a105debe0167314"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDMAP_PROTOCOL_20261216.md"
PROTOCOL_SHA = "5a22190fb4413baa0ea52eae38a70c8044e34bf3ed0cfa9107086c7ceb562889"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    items, _ = articles(doc)
    actual = min(items[k]["retrieved"] for k, *_ in model.REPORTS)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= actual[:10]:
            raise ValueError("review acquisition")
        groups = model.local(items, g["windows"][-1]["cities"])
        for lag in (0, 7):
            tape, press = model.replay(g, groups, lag)
            q = score(g, tape, cal)
            q["press"] = press
            q["matched"] = {
                k: model.matched(tape, g["groups"][k])
                for k in ("primary", "other48", "market16")
            }
            if not lag:
                z = results[stage] = q
                z["loss"] = loss(g, tape)
            else:
                z["delay"] = q
        z["checks"]["new_period"] = False
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundmap")
    out.update(post_hoc=True, independent_city_verified=False, funding_retrieved=actual)
    return out


if __name__ == "__main__":
    run(build)
