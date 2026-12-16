"""Replay a quarterly distribution warning with a second, disjoint reference set."""

from . import city_resale_quartileturn as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-deeddepth-20261216-v1.json"
PARENT_SHA = "8d21f58d7705995c1a7ad99a0d75f48726ad309115438e436dc00b7db98b5451"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_QUARTILETURN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "7623166fb60d15ecf8ed0b00a17825be23a8953042a308fc7c63c771e9678c2a"


def study(g, cal, lag, **options):
    tape = model.replay(g, cal, lag, **options)
    z = score(g, tape, cal)
    z["waves"] = {w["origin"]: w["waves"] for w in tape}
    z["matches"] = {
        name: model.matches(tape[0 if name == "primary" else 19 :], g["groups"][name])
        for name in model.GROUPS
    }
    z["loss"] = loss(g, tape)
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        lag = 2 if stage == "initial" else 1
        z = results[stage] = study(g, cal, lag)
        z["stress"] = study(g, cal, lag, stress=True)
        z["alternate"] = study(g, cal, lag, alternate=True)
        z["checks"].update(
            stress=all(z["stress"]["checks"][k] for k in model.GROUPS),
            alternate=z["alternate"]["checks"]["primary"],
            new_period=False,
        )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_quartileturn"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
