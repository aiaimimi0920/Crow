"""Audit what improved national timing could achieve at fixed local resolution."""

from . import city_resale_ninescope as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-ninejoint-20261216-v1.json"
PARENT_SHA = "2f9ad4c957b01c9d949f842769969e25237b57b15826d7af658efc9b9f0a8785"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_NINESCOPE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "9548f129b1123fbd93f8174cf14d6e3458393c0cc0604f28397bc47a7c5845fd"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    original = read(doc, "city-resale-nineturn-20261216-v1.json")
    results = {
        stage: model.audit(g, stage, cal, original[stage]["waves"])
        for stage, g in read(doc, PANEL).items()
    }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_ninescope"
    )
    out.update(oracle_only=True, independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
