"""Compare moving and frozen activity ranks within the same decline calls."""

from . import city_resale_volanchor as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_ridership import load
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-upmass-20261214-v1.json"
PARENT_SHA = "e556c7fef791b7c28983f63ad60b58d30c347284f7375880fb2bb68891f2e8bb"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOLANCHOR_PROTOCOL_20261214.md"
PROTOCOL_SHA = "f67abfdf4ee50c3180309a1b41af9e63e12a4f7d4339a0a75e1a092eb75e4282"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    series = load(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {k: k for k in model.ARMS if k != "N"},
        [(pair, series) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_volanchor"
    )


if __name__ == "__main__":
    run(build)
