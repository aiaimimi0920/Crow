"""Test early warnings before local prices turn against the research call."""

from . import city_resale_fanbrake as base
from . import city_resale_shiearly as model
from .city_fold_harness import run
from .city_resale_shiwedge import funding
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-shiwedge-20261216-v1.json"
PARENT_SHA = "0c3819e4426c3c03d81478e0097ada81acad5bc8b836f87cc0b3a92b6f130bad"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SHIEARLY_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4dde06bbfd688fec37b43bdce7872b6db31b95615bfc612be7877fe2d8a4da0d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    _, stamp = funding(doc)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("real retrieval clock")
        src = doc["publication_proxy"][stage]

        def evaluate(source, g=g, stage=stage):
            tape = model.replay(g, cal, stage, source["calendar"])
            report = score(g, tape, cal)
            model.summarize_early(report, tape)
            return report, tape

        z, tape = evaluate(src)
        results[stage] = z
        z["loss"] = base.loss(g, tape)
        late, _ = evaluate(src["delayed"])
        z["delayed"] = late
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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_shiearly"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
