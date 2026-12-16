"""Test one preregistered signal against A under the existing publication clock."""

from . import city_resale_shibor as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pacefade-20261216-v1.json"
PARENT_SHA = "3cecc69aa7651d26be3f55e5232a179b68130c173050c5cd11aa632f74e5bbe6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SHIBOR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "92526a23e88032b6a86f792b445e5bce86e815cb14d9d5a0769621c7f63b91d0"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    prices, stamp = model.sources()
    doc["sources"].update(model.HASHES)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review real availability")

        def evaluate(mode, g=g, stage=stage):
            tape = model.replay(
                g, doc["publication_proxy"][stage]["rows"], prices, mode
            )
            z = score(g, tape, cal)
            z["calendar"] = {w["origin"]: w["rates"] for w in tape}
            return z

        z = results[stage] = evaluate("issue")
        modes = ["delayed", "fixed"] if stage == "revision" else ["delayed"]
        z["alternatives"] = {mode: evaluate(mode) for mode in modes}
        model.gates(z)
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_shibor")
    out.update(
        post_hoc=True, independent_city_verified=False, earliest_rate_download=stamp
    )
    return out


if __name__ == "__main__":
    run(build)
