"""Evaluate a cap on expansions using a separate market at the same timestamp."""

from . import city_resale_breadthscale as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-unionrange-20261214-v1.json"
PARENT_SHA = "fcfedf43d1d745aa396217726de2fea0b70e00111e54b0e6178f28785737f8fc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BREADTHSCALE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "10438f5b635bba24b5801cb5764aff2927f1d5bba9890309aabdf0583dbe7aef"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A", "C": "B"},
        [
            ((pair, records), peers)
            for pair, peers in zip(calendars(doc, books), reversed(books), strict=True)
        ],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_breadthscale"
    )


if __name__ == "__main__":
    run(build)
