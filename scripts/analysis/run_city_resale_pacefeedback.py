"""Dated feedback restricted to the frozen rebound study population."""

from .city_fold_harness import run
from .city_resale_landentry import GROUPS
from .city_resale_pacefeedback import bank, passes, report
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-reboundpace-20261217-v1.json"
PARENT_SHA = "ec294e13853f999962516185b93d0ba3d687ca0f2c1136e3be9f2f8787c1763e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PACEFEEDBACK_PROTOCOL_20261217.md"
PROTOCOL_SHA = "d0556cc2a5baf9f3793dfdb221256eac50bd2c073d520cc714e7bec48f87a0d5"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    results = {}
    for s, g in read(doc, PANEL).items():
        prior = doc["publication_proxy"][s]
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        history = bank(prior["other48"]["ledger"], cal)
        z = results[s] = {"checks": {"independent": False}}
        for name in GROUPS:
            origins = list(issued)[0 if name == "primary" else 19 :]
            q = z[name] = report(
                prior[name], history, issued, origins, g["groups"][name]
            )
            z["checks"][name] = passes(q)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pacefeedback"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
