"""Score the time profile only after freezing both prediction clocks."""

from . import city_resale_demandhorizon as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-demandclock-20261214-v1.json"
PARENT_SHA = "2fc806cdd430820fb4177f2d71cf24ac408261be0db0ed8d60395f94dfe3dd5d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEMANDHORIZON_PROTOCOL_20261214.md"
PROTOCOL_SHA = "bea12b86b7cdadf5854a42a78682a9000a551c4f1822221ffae9a272ada6a146"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    panels, stamp = history(doc, books)
    pairs = calendars(doc, books)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), panels) for pair in pairs],
    )
    seq = proxy["primary"]["initial"]["windows"][-156:]
    rankings = {
        scope: model.diagnostics(pair, panels, seq)
        for scope, pair in zip(("main", "market16"), pairs, strict=True)
    }
    for stage in result.values():
        for scope, v in rankings.items():
            stage["checks"][scope + "_lead"] = model.qualifies(v)
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_demandhorizon"
    )
    out.update(rankings=rankings, monthly_extracted=stamp)
    return out


if __name__ == "__main__":
    run(build)
