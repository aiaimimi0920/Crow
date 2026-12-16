"""Audit locked probabilities, keeping every prediction and comparison unchanged."""

from .city_fold_harness import run
from .city_resale_callresolution import analyze
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-callbreadth-20261214-v2.json"
PARENT_SHA = "84a474bd156c0aca5670d317c6d2c32fcb8130486a91b3046faa6d37b189d54e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CALLRESOLUTION_PROTOCOL_20261214.md"
PROTOCOL_SHA = "672ce64050006eaa6408cbec8b04dd0dce60636e06aaad6da18e62a89880335d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = doc["publication_proxy"]
    analyze(result, books)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_callresolution"
    )


if __name__ == "__main__":
    run(build)
