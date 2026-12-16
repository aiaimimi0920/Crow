"""Contrast price booms at policy announcements with unflagged peers."""

from . import city_resale_twins as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-edict-20261214-v1.json"
PARENT_SHA = "bb32f9c2ca1f70faa069a0a799ced42582a86b5972abd39fe31b5d02aeaff320"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TWINS_PROTOCOL_20261214.md"
PROTOCOL_SHA = "7f8a49561031ea2ae209bc746243aa7ae0adcee49c9871241924bdc16a5a3929"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    data = doc["events"]
    views = ((*books, data), (*books[::-1], data))
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    for s, r in results.items():
        for key in ("results", "transfer"):
            for name, panel in r[key].items():
                base = doc["publication_proxy"][s][key][name]
                if any(
                    panel[q]["scores"]["D"] != base[q]["scores"]["Y"]
                    for q in ("all", "recent")
                ):
                    raise ValueError("unmatched news control")
    return receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_twins")


if __name__ == "__main__":
    run(build)
