"""Run locked city and provincial lending/deposit lead tests separately."""

from . import city_resale_banklead as model
from .city_fold_harness import run
from .city_resale_cashgeo import load as east
from .city_resale_fanbrake import loss
from .city_resale_provincesave import load as central
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankbook-20261216-v1.json"
PARENT_SHA = "681efcfd2f92129a9d5f081cf281f6d8595ca1b397b93ae0b461d404e1e0d458"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKLEAD_PROTOCOL_20261216.md"
PROTOCOL_SHA = "145b27c7e90e019d9830f07b9b4969e89d046c008ca55cebf091bd79fe40505a"


def check(z):
    for tag, signal in z["signal"].items():
        outside = signal["outside"]
        late = z["delayed"]["audit"][tag]["P"]
        scores = z["results"][tag]["all"]["scores"]
        z["checks"]["extra_" + tag] = (
            outside["net"] > 0
            and outside["delta"] <= 0
            and late["net"] >= 0
            and late["delta"] <= 0
            and z["loss"][tag]["passed"]
            and all(
                scores["P"]["hits"] > scores[a]["hits"]
                and scores["P"]["mae_pp"] <= scores[a]["mae_pp"]
                for a in "BCD"
            )
        )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    banks = central() | east()
    first = min(
        [doc["extracted_at"][:10]]
        + [r["taken"][:10] for b in banks.values() for r in b.values()]
    )
    results = {}
    for stage, g in panel.items():
        local = doc["publication_proxy"][stage]
        if max(w["issued_on"] for w in g["windows"]) >= first:
            raise ValueError("actual retrieval clock")

        def evaluate(main=False, g=g, stage=stage, **kwargs):
            tape = model.replay(g, cal, stage, **kwargs)
            report = score(g, tape, cal)
            model.summarize(report)
            if main:
                report["loss"] = loss(g, tape)
            return report

        z = results[stage] = evaluate(True, city=local["rows"])
        z["delayed"] = evaluate(city=local["delayed"]["rows"])
        p = z["province"] = evaluate(True, provinces=banks)
        p["delayed"] = evaluate(provinces=banks, delay=7)
        p["household"] = evaluate(provinces=banks, household=True)
        check(z)
        check(p)
        z["checks"]["province"] = all(p["checks"].values())
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_banklead"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
