"""Estimate local transition risk across the publication gap."""

from . import city_resale_spellrisk as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-mixswitch-20261214-v1.json"
PARENT_SHA = "f959b27b1f67bbcea185086445ccafea4108faa01d79c73bad123e02a7c154fa"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SPELLRISK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "fd9763d2b65fd789fe41e5289409158ffb01ecc8a91d1ddcd4445c5fa20124ff"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [(pair, records) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_spellrisk"
    )


if __name__ == "__main__":
    run(build)
