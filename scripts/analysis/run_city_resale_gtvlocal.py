"""Test local prices against fixed dates and cyclically shifted platform signals."""

from . import city_resale_gtvlocal as model
from .city_fold_harness import run
from .city_resale_gtv import sources as disclosures
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-gtvearly-20261216-v1.json"
PARENT_SHA = "b7cd9973c31e397da4526b4bca9d0067581d4d6e45406a2ce093317ec4bbdeef"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_GTVLOCAL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "37f67db8496a4f33f0ba9ac432e8d59daaf0f7b097cb4e1617c147c6fe3cff37"


def study(g, cal, stage, data, delay):
    tape = model.replay(g, cal, stage, data, delay)
    z = score(g, tape, cal)
    z["reports"] = {w["origin"]: w["release"] for w in tape if w["release"]}
    for key, r in z["signal"].items():
        r.update(
            model.contrast(tape if key == "primary" else tape[19:], g["groups"][key])
        )
        if r["rotations"][0]["net"] != z["audit"][key]["P"]["net"]:
            raise ValueError("inconsistent shifted calls")
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    data, first = disclosures(doc)
    results = {}
    for stage, g in read(doc, PANEL).items():
        if max(w["issued_on"] for w in g["windows"]) >= first[:10]:
            raise ValueError("review actual retrieval")
        z = results[stage] = study(g, cal, stage, data, 0)
        z["delay"] = study(g, cal, stage, data, 7)
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_gtvlocal"
    )
    out.update(
        post_hoc=True, independent_city_verified=False, first_gtv_retrieval=first
    )
    return out


if __name__ == "__main__":
    run(build)
