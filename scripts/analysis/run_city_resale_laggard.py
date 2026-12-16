"""Check participation stalls."""

from . import city_resale_laggard as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-netflat-20261214-v1.json"
PARENT_SHA = "9be07ee8ec9d9e4460fde75be941615340e8d7a0dacb46c23f555d0e60317dc7"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LAGGARD_PROTOCOL_20261214.md"
PROTOCOL_SHA = "3a0deefa61bd2895da48be8e23c6872b7670f504b4adbafbf988b96b90e88b31"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    views = (books, books[::-1])
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_laggard"
    )


if __name__ == "__main__":
    run(build)
