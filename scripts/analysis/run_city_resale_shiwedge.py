"""Replay the matched-maturity spread strictly before each issue."""

from . import city_resale_fanbrake as base
from . import city_resale_shiwedge as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-shifront-20261216-v1.json"
PARENT_SHA = "a650656b5fda4437c579631a3a74bb1368fcc8400f6e42dd9aaf0b26d7dc833a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SHIWEDGE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "a021684c589604ec7e4e04f7484ce21c44fde2f2947f23fe4c337a4e293d2dd1"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    quotes, stamp = model.funding(doc)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("real retrieval clock")

        def evaluate(delay, g=g, stage=stage):
            tape = model.replay(g, cal, stage, quotes, delay)
            report = score(g, tape, cal)
            report["calendar"] = {w["origin"]: w["rates"] for w in tape}
            model.summarize(report)
            if not delay:
                report["loss"] = base.loss(g, tape)
            return report

        z = results[stage] = evaluate(0)
        late = z["delayed"] = evaluate(5)
        for tag, signal in z["signal"].items():
            outside = signal["drop_discovery"]
            delayed = late["audit"][tag]["P"]
            s = z["results"][tag]["all"]["scores"]
            z["checks"]["extra_" + tag] = (
                all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
                and outside["net"] > 0
                and outside["delta"] <= 0
                and delayed["net"] >= 0
                and delayed["delta"] <= 0
                and z["loss"][tag]["passed"]
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_shiwedge"
    )
    out.update(post_hoc=True, independent_city_verified=False, common_days=len(quotes))
    return out


if __name__ == "__main__":
    run(build)
