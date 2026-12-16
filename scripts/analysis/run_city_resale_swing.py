"""Run the descending-swing study."""

from . import city_resale_swing as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-scout-20261214-v1.json"
PARENT_SHA = "7227c6b03476385d3db18eafddc411a967186cfd971b7981d19bd14c6f1eab7d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SWING_PROTOCOL_20261214.md"
PROTOCOL_SHA = "a88c66fb6004849d01498d53084973124603c3e33e5134f164ce2fbea79c2811"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    views = (books, books[::-1])
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_swing")


if __name__ == "__main__":
    run(build)
