"""Check fixed three-city unanimity against all triplets."""

from . import city_resale_beacon as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-clamp-20261214-v1.json"
PARENT_SHA = "3aba20bfc6f1255b52ab32a3290232408cd18cd9396154a8dd88bf087512ad5d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BEACON_PROTOCOL_20261214.md"
PROTOCOL_SHA = "06c821b9b633ec97296ce2599f21f3c73bfed900105ec5674f7d74c0c9454f34"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    views = ((books[0], books[0]), books[::-1])
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_beacon")


if __name__ == "__main__":
    run(build)
