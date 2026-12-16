"""Replay the complementary pre-turn test using the pinned daily vote clock."""

from . import city_resale_brokerlead as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-broker-20261216-v1.json"
PARENT_SHA = "4bdfb285103fe36a6a938c217369ec1ae1c1c50a12f2337b754d5485089a7436"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BROKERLEAD_PROTOCOL_20261216.md"
PROTOCOL_SHA = "d8b211b9df852c97ebcf65bf5be4f7a1d00237dc91950701c51478f19ba4085f"


def study(g, cal, stage, base):
    tape = model.replay(g, cal, stage, base["geography"]["quotes"])
    for w in tape:
        if w["rows"].keys() & base["rows"].get(w["origin"], {}).keys():
            raise ValueError("overlap with post-turn study")
    z = score(g, tape, cal)
    z["oracle_only"] = model.audit(tape, g["groups"])
    if z["oracle_only"]["beijing"]["net"] != z["audit"]["primary"]["P"]["net"]:
        raise ValueError("primary broker geography changed")
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        base = doc["publication_proxy"][stage]
        z = results[stage] = study(g, cal, stage, base)
        z["delay"] = study(g, cal, stage, base["delay"])
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_brokerlead"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        first_broker_retrieval=doc["first_broker_retrieval"],
    )
    return out


if __name__ == "__main__":
    run(build)
