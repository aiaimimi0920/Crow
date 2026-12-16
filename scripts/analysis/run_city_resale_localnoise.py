"""Audit same-month residuals and test previously observed local instability."""

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_localnoise import Study, matched
from .city_resale_peerodds import reconcile
from .run_city_resale_churn import compare
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-peerodds-20261214-v1.json"
PARENT_SHA = "98377c6b3c2efe3442d2b776df9ebd2f1c05cad269cc20f6ed54d9e5f4535917"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOCALNOISE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "e0e11cbb5ce5d4bd4b11b337543ad97112e7ce1cf3b9e705351445c431933251"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    diagnosis = {
        s: matched(p["results"], books[0]) for s, p in doc["publication_proxy"].items()
    }
    records = supplies(doc)
    panels, _ = history(doc, books)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = compare(
        doc,
        proxy,
        markets,
        Study(books),
        {"D": "D", "A": "A", "R": "B"},
        [((pair, records), panels) for pair in calendars(doc, books)],
    )
    reconcile(result)
    for stage, data in result.items():
        data["parent_residuals"] = diagnosis[stage]
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_localnoise"
    )


if __name__ == "__main__":
    run(build)
