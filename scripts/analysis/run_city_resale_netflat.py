"""Check zero-sum price paths."""

from . import city_resale_netflat as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-landbid-20261214-v1.json"
PARENT_SHA = "cb7f7eb78fd9292d98292b2c1f6695c3e91715cec5edb44ffc685ea35a66762e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_NETFLAT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "110a5d4029f5ced6659602ddff572eea534714550cbf47a447ed04e3403323ed"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    views = (books, books[::-1])
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_netflat"
    )


if __name__ == "__main__":
    run(build)
