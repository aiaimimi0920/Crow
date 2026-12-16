"""Compare annual growth to the preceding monthly release, not a year ago."""

from . import city_resale_bankstep as model
from .city_fold_harness import run
from .city_resale_bankbook import sources as balances
from .city_resale_cashgeo import load as east
from .city_resale_fanbrake import loss
from .city_resale_provincesave import load as central
from .run_city_resale_arrival import score
from .run_city_resale_banklead import check
from .run_city_resale_bankyear import local
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-banklead-20261216-v1.json"
PARENT_SHA = "a703a387264f2bdaf94ae84497970f8f314b2f790529320f8b2efcdb084e8513"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKSTEP_PROTOCOL_20261216.md"
PROTOCOL_SHA = "bb3d4e3d212b8e9881628f5a358e4c44041c7c64b8502825f2fc75a7fcbbeddb"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    prior, first = local(doc)
    series, stamp = balances(doc, prior)
    regions = central() | east()
    city, province = model.ledgers(series["total"], regions)
    first = min(
        first[:10],
        stamp[:10],
        min(r["taken"][:10] for b in regions.values() for r in b.values()),
    )
    results = {}
    for stage, g in panel.items():
        parent = doc["publication_proxy"][stage]
        if max(w["issued_on"] for w in g["windows"]) >= first:
            raise ValueError("actual retrieval clock")

        def evaluate(old, banks, delay=0, g=g, stage=stage):
            tape = model.run_steps(g, cal, stage, old, banks, delay)
            report = score(g, tape, cal)
            model.compare(report, old)
            if not delay:
                report["loss"] = loss(g, tape)
                report["delayed"] = evaluate(old["delayed"], banks, 7, g, stage)
                check(report)
            return report

        z = results[stage] = evaluate(parent, city)
        p = z["province"] = evaluate(parent["province"], province)
        z["checks"]["province"] = all(p["checks"].values())
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankstep"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
