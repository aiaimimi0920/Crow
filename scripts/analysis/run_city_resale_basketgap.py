"""Describe panel-selection risk, never certify a new forecast."""

from .city_fold_harness import run
from .city_resale_basketgap import evaluate
from .run_city_resale_flatfill import sources
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-midshort-20261215-v1.json"
PARENT_SHA = "89e2cebead6955b6fba2eeabca3773e8e5181d5b448a2b948f813cfcef6da20c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BASKETGAP_PROTOCOL_20261215.md"
PROTOCOL_SHA = "f73223aaeac712dfff4f0afe2417aa497fb38f2f01cd86269ee13e320613a334"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    proxy = doc["publication_proxy"]
    info = evaluate(proxy, cal)
    final = receipt(
        doc, proxy, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_basketgap"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        diagnostic_only=True,
        passed=False,
        independent_city_verified=False,
        basket=info,
    )
    return final


if __name__ == "__main__":
    run(build)
