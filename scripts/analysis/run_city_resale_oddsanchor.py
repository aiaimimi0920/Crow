"""Use the frozen score with same-pool monthly prevalence."""

from . import city_resale_oddsanchor as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-duel-20261214-v1.json"
PARENT_SHA = "5630197907499ad2593629b77356eba064fcb3250a882ba60860231b4094b179"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ODDSANCHOR_PROTOCOL_20261214.md"
PROTOCOL_SHA = "f762459c8f319961b714a0014dbe33b524bb2dcbda2b0b58890c0b91ff221091"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    main, ref = calendars(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D"},
        [(pair, doc["publication_proxy"]) for pair in (main, ref)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_oddsanchor"
    )


if __name__ == "__main__":
    run(build)
