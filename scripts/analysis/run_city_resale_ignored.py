"""Compare accepted and rejected one-month reversals."""

from . import city_resale_ignored as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-echo-20261214-v1.json"
PARENT_SHA = "4bc48f0c488b31c8a35f9c202c8b9f3895ea7967f936e051dde492f5cf04be62"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_IGNORED_PROTOCOL_20261214.md"
PROTOCOL_SHA = "5359f7a51290cbf9c1d57eb2faef49ff9da22aade901ef9ea1f3e0407d1c5bfa"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    views = (books, books[::-1])
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_ignored"
    )


if __name__ == "__main__":
    run(build)
