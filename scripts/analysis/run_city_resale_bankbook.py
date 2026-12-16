"""Test total, household and long-loan balance ratios without pooling currencies."""

from . import city_resale_bankbook as model
from . import city_resale_fanbrake as base
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_bankyear import local
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankyear-20261216-v1.json"
PARENT_SHA = "ca550048fdd3f2048e8e1e4de89c17536d0e914f119a0dc325085002464ac14b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKBOOK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "33156857e12e81b743a10cafb54f8204eba82ca95b2e86e2fcb11d155709327d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    prior, first = local(doc)
    banks, stamp = model.sources(doc, prior)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= min(first, stamp)[:10]:
            raise ValueError("real retrieval clock")

        def evaluate(key, delay, g=g, stage=stage):
            tape = model.replay(g, cal, stage, banks[key], delay)
            report = score(g, tape, cal)
            model.summarize(report)
            if not delay and key == "total":
                report["loss"] = base.loss(g, tape)
            return report

        z = results[stage] = evaluate("total", 0)
        z["alternatives"] = {k: evaluate(k, 0) for k in ("household", "long")}
        late = z["delayed"] = evaluate("total", 7)
        for tag, signal in z["signal"].items():
            delayed = late["audit"][tag]["P"]
            s = z["results"][tag]["all"]["scores"]
            z["checks"]["extra_" + tag] = (
                all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
                and all(
                    signal[k]["net"] > 0 and signal[k]["delta"] <= 0
                    for k in ("clean", "outside")
                )
                and delayed["net"] >= 0
                and delayed["delta"] <= 0
                and z["loss"][tag]["passed"]
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankbook"
    )
    out.update(post_hoc=True, independent_city_verified=False, extracted_at=stamp)
    return out


if __name__ == "__main__":
    run(build)
