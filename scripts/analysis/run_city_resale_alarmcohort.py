"""Replay locked public-clock warnings; no change to issued forecasts."""

from . import city_resale_alarmcohort as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-alarmexit-20261216-v1.json"
PARENT_SHA = "9acdd7107db1b59342ae1580eb1a32a59ca1bc075f5fd574d16792531c3ee6d6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ALARMCOHORT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "f14abd4c6bee4dfbb6ff489ba490a4fd07298e8328e97bbbc5ebc48f7f3a0ced"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    votes = read(doc, "city-resale-votetwin-20261215-v1.json")
    results = {}
    for stage, g in panel.items():
        prior = doc["publication_proxy"][stage]
        tape = model.replay(panel, cal, stage, prior["rows"], votes)
        z = results[stage] = score(g, tape, cal)
        z["loss"] = loss(g, tape)
        model.summarize(z)
        for tag, q in z["signal"].items():
            if (
                prior["results"][tag]["all"]["scores"]["P"]
                != z["results"][tag]["all"]["scores"]["P"]
            ):
                raise ValueError("different alert exit")
            z["checks"]["selection_" + tag] = (
                q["matched"]["observed"] > q["matched"]["expected"]
                and q["pressure"]["outside"] > 0
                and q["pressure"]["drop_six"] > 0
                and z["loss"][tag]["passed"]
            )
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_alarmcohort"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
