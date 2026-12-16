"""Test one preregistered signal against A under the existing publication clock."""

from . import city_resale_paceband as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fanmarket-20261216-v1.json"
PARENT_SHA = "f4c42f1f61942af4e75a478428fff603d4336cb203d10ab85bb8a4c6c1c299f8"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PACEBAND_PROTOCOL_20261216.md"
PROTOCOL_SHA = "89ace8b819a63f527d56493d9d88c5eb40bd3626b300a10ac536e2c1d42678a6"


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
        results[stage] = model.score(
            g, model.replay(g, cal, stage), alerts[stage]["rows"]
        )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_paceband"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
    )
    return out


if __name__ == "__main__":
    run(build)
