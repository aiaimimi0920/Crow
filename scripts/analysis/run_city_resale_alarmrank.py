"""Replay locked public-clock warnings; no change to issued forecasts."""

from . import city_resale_alarmrank as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-alarmquota-20261216-v1.json"
PARENT_SHA = "cac3aa6fcd16b873ae3f4611503bb7faff6479ad0ecfc2c61adfbcb140426cc3"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ALARMRANK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "3412d1b47dfc524bbed8038910fc3390bc3359335df904cf1cbb517f1ea6f8f9"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    controls = doc["publication_proxy"]
    results = {}
    for stage, g in panel.items():
        prior = controls[stage]
        tape = model.replay(g, cal, stage, prior["rows"], 36)
        z = results[stage] = score(g, tape, cal)
        z["loss"] = loss(g, tape)
        model.diagnose(z, g)
        for width in (12, 60):
            q = z[str(width)] = score(
                g, model.replay(g, cal, stage, prior["rows"], width), cal
            )
            model.diagnose(q, g)
        for tag in model.TAGS:
            if any(
                q["results"][tag]["all"]["scores"]["B"]
                != prior["results"][tag]["all"]["scores"]["B"]
                for q in (z, z["12"], z["60"])
            ):
                raise ValueError("changed alarm")
            added = z["signal"][tag]["all"]["P"]
            z["checks"]["extra_" + tag] = (
                min(added[k] for k in ("net", "adverse", "drop_six", "recent")) > 0
                and added["mae_change_pp"] <= 0
            )
        for tag, q in z["loss"].items():
            z["checks"]["loss_" + tag] = q["passed"]
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_alarmrank"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        first_print=model.first(panel, results),
    )
    return out


if __name__ == "__main__":
    run(build)
