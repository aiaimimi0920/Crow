"""Replay locked public-clock warnings; no change to issued forecasts."""

from . import city_resale_alarmquota as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-latchseed-20261216-v1.json"
PARENT_SHA = "7f58ee680aa80332383fc47ebc4f96837d7c6e662adc2c83b6857b610550c233"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ALARMQUOTA_PROTOCOL_20261216.md"
PROTOCOL_SHA = "022c76a879fdabe6a35da020cdb3fc236ef30b9b200e49cf18d141b8090d75b3"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    cohort = read(doc, "city-resale-alarmcohort-20261216-v1.json")
    results = {}
    for stage, g in panel.items():
        tapes = model.replay(g, cal, stage, cohort[stage]["rows"])
        z = results[stage] = score(g, tapes["transfer"], cal)
        for key, tape in tapes.items():
            if key == "transfer":
                target = z
            else:
                target = z[key] = score(g, tape, cal)
            model.audit(target, g, tape, key == "local")
            for tag in model.TAGS:
                sc = target["results"][tag]["all"]["scores"]
                old = cohort[stage]["results"][tag]["all"]["scores"]
                if sc["B"] != old["P"] or (key == "local" and sc["D"] != old["B"]):
                    raise ValueError("quota control drift")
        z["loss"] = loss(g, tapes["transfer"])
        for tag, stats in z["loss"].items():
            z["checks"]["loss_" + tag] = stats["passed"]
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_alarmquota"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        first_print=model.first(panel, results),
    )
    return out


if __name__ == "__main__":
    run(build)
