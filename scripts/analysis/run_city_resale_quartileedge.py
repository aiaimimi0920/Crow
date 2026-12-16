"""Check monthly deceleration while market-wide quarterly growth still strengthens."""

from . import city_resale_quartileedge as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .city_resale_quartileturn import GROUPS, matches
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-quartileturn-20261216-v1.json"
PARENT_SHA = "c6162389bac2108366f39a4c4201e17ba0c282761e83ee746d64f1de00512914"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_QUARTILEEDGE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "9144eb630306bdf6927498102d7439bd25c75d23008a0d92ef47d4afd8418202"


def study(g, cal, lag, parent, **options):
    tape = model.replay(g, cal, lag, parent, **options)
    z = score(g, tape, cal)
    z["waves"] = {w["origin"]: w["waves"] for w in tape}
    z["matches"] = {}
    z["contrast"] = {}
    for tag in GROUPS:
        seq = tape if tag == "primary" else tape[19:]
        z["matches"][tag] = matches(seq, g["groups"][tag])
        z["contrast"][tag] = model.contrast(parent["audit"][tag], z["audit"][tag])
    z["loss"] = loss(g, tape)
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    results = {}
    for stage, g in panel.items():
        lag = 2 if stage == "initial" else 1
        parent = doc["publication_proxy"][stage]
        z = results[stage] = study(g, cal, lag, parent)
        z["stress"] = study(g, cal, lag, parent["stress"], stress=True)
        z["alternate"] = study(g, cal, lag, parent["alternate"], alternate=True)
        z["checks"].update(
            stress=all(z["stress"]["checks"][k] for k in GROUPS),
            alternate=z["alternate"]["checks"]["primary"],
            new_period=False,
        )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_quartileedge"
    )
    out["alignment"] = {k: model.align(panel, results, k) for k in GROUPS}
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
