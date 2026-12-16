"""Test scheduled resale eligibility and explicit cancellations separately."""

from . import city_resale_deedopen as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundmap-20261216-v1.json"
PARENT_SHA = "0f8472deee4147b6e5e6dd4f3444eaf734755c58e3f1d9ef084cf59cb2fd21f1"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEEDOPEN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "bdb7d919ce79e57508494bb3a8a30581cd51719585bace198308f7f8316e5428"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    items = model.records(doc)
    actual = min(r["retrieved"] for r in items)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= actual[:10]:
            raise ValueError("review acquisition")
        for lag in (0, 7):
            tape, plan = model.replay(g, items, lag)
            q = score(g, tape, cal)
            q["plan"] = plan
            model.diagnose(g, q, plan)
            if not lag:
                z = results[stage] = q
                z["loss"] = loss(g, tape)
            else:
                z["delay"] = q
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_deedopen"
    )
    out.update(post_hoc=True, independent_city_verified=False, policy_retrieved=actual)
    return out


if __name__ == "__main__":
    run(build)
