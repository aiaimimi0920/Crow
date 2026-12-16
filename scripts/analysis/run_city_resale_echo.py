"""Check recurring seasonal price excursions."""

from . import city_resale_echo as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-standing-20261214-v1.json"
PARENT_SHA = "1e5302389bb64879579b0f2dd32436e9d1b1679b62a841dd3b8f3e7322489565"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ECHO_PROTOCOL_20261214.md"
PROTOCOL_SHA = "43886dec44dd6dfd7859fc5df9baa23c83ebe3a22d7663e217a92cbd5cd00cb2"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    views = (books, books[::-1])
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_echo")


if __name__ == "__main__":
    run(build)
