"""Paired Guangzhou registration and resale contract-share replay."""

from . import city_resale_gzjoint as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .city_resale_unitmix import gz_rows
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-gzshare-20261216-v1.json"
PARENT_SHA = "44cfc7760a00155ddcc5da515acfbb98f9d61ee789d664f4ab5e4f6ff49e9972"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_GZJOINT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "2971741981135f594615afd3a964fb91e345cbc6dff76f87231e7a3da890d3d6"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    book = gz_rows(doc)
    results = {}
    for stage, g in panel.items():
        parent = doc["publication_proxy"][stage]
        for delay, source in ((0, parent), (7, parent["delayed"])):
            tape = model.replay(g, source["rows"], book, delay)
            q = score(g, tape, cal)
            model.summarize(q)
            if not delay:
                z = results[stage] = q
                z["loss"] = loss(g, tape)
            else:
                z["delayed"] = q
        z["checks"].update(
            new_period=False,
            confirmed_elsewhere=False,
            robust=all(
                v["agreement"]["P"]["missing"][0] > 0
                and v["agreement"]["P"]["outside"]["net"] > 0
                and v["agreement"]["P"]["unique"]["net"] > 0
                for v in (z, q)
            )
            and z["loss"]["other48"]["passed"],
        )
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_gzjoint")
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        gzshare_retrieved=doc["gzshare_retrieved"],
    )
    return out


if __name__ == "__main__":
    run(build)
