"""Test one preregistered signal against A under the existing publication clock."""

from . import city_resale_pacefade as model
from .city_fold_harness import run
from .city_resale_paceband import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-paceband-20261216-v1.json"
PARENT_SHA = "6455574992e3b2800d409eaa8a59fb8db154bcf7c19c3a84e46a68ba2daa258d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PACEFADE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "0dddcb18bf788e7a2847e8723d265bcb218fb0d4c3648d8e956c80b72ebfd231"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    alerts = read(doc, "city-resale-fanbrake-20261216-v1.json")
    results = {}
    for stage, g in panel.items():
        results[stage] = score(
            g,
            model.replay(g, cal, stage, doc["publication_proxy"][stage]["rows"]),
            alerts[stage]["rows"],
        )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pacefade"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
    )
    return out


if __name__ == "__main__":
    run(build)
