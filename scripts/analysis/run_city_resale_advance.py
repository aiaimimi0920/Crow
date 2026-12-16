"""Run the corrected-panel study of advance warnings for stale forecasts."""

from . import city_resale_advance as advance
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-trail-20261214-v1.json"
PARENT_SHA = "cf46de73f0a728ef80c669d4b17de0db21c67aba0953e9ebfa6e9f06f75371c3"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ADVANCE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "7fe8642e751f9f502f9df7c24a59cbf2d44965100b5c37c1545c706705aa9047"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    results = {
        s: evaluate(s, proxy, markets, books, doc["publication_proxy"][s], advance)
        for s in STAGES
    }
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_advance"
    )


if __name__ == "__main__":
    run(build)
