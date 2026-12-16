"""Proof-only ceiling, with no change to the live forecast set."""

from . import city_resale_bearlimit as model
from .city_fold_harness import run
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bearshrink-20261216-v1.json"
PARENT_SHA = "9b8edc8231ce904f5e0692d1c0acdcdf56dd53c6b7f82ab15643de5580b11737"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BEARLIMIT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "0bd549e06ed38b7e900476a9324a00969f0a146954f4e3ec83cb00292bdf0aac"
PAIR = "city-resale-bearpair-20261216-v1.json"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    prior = read(doc, PAIR)
    results = {}
    for stage, g in read(doc, PANEL).items():
        cases = model.observations(
            g, prior[stage]["rows"], doc["publication_proxy"][stage]["rows"]
        )
        z = results[stage] = {
            "checks": {"predictive": False},
            "cases": cases,
            "bounds": {},
        }
        for name in ("primary", "other48", "market16"):
            rows = [r for r in cases if r["city"] in g["groups"][name]]
            z["bounds"][name] = {
                "all": model.study(rows),
                "late": model.study([r for r in rows if r["origin"][:4] >= "2022"]),
                "outside": model.study([r for r in rows if r["city"] != "北京"]),
            }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bearlimit"
    )
    out.update(oracle_only=True, post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
