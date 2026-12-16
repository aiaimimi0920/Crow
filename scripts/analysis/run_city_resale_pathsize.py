"""Compare risk weighting with group shrinkage and magnitude ranking."""

from . import city_resale_pathsize as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathmix-20261216-v1.json"
PARENT_SHA = "f5196bc699f40d8b7d76537519ad33befc8b62950d26cf1da59b662e30f95c23"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHSIZE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "4bf9a74793e2e30a3ef3e75093de44245d28fb2ce0fca5b478c7f094b26048fe"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {
        stage: model.replay(
            g, doc["publication_proxy"][stage], cal, 2 if stage == "initial" else 1
        )
        for stage, g in read(doc, PANEL).items()
    }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathsize"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
