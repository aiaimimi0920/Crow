"""Replay locked public-clock warnings; no change to issued forecasts."""

from . import city_resale_latchtransfer as model
from .city_fold_harness import run
from .city_resale_fanbrake import loss
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-votepair-20261216-v1.json"
PARENT_SHA = "3858193084fcc6d0965ec2d8880757ad3263b07881840da0811e8f7da7954cad"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LATCHTRANSFER_PROTOCOL_20261216.md"
PROTOCOL_SHA = "8a11c8e7a9ec2d975bb9cc5f7313524b700800ef64f9c7ffd9e92282f3f45696"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    alarms = read(doc, "city-resale-alarmexit-20261216-v1.json")
    results = {}
    for stage, g in panel.items():
        prior = doc["publication_proxy"][stage]
        tapes = model.replay(g, cal, stage, prior["rows"], alarms[stage]["rows"])
        z = results[stage] = score(g, tapes["joint"], cal)
        z["loss"] = loss(g, tapes["joint"])
        model.summarize(z)
        for key in ("transfer", "strict"):
            q = z[key] = score(g, tapes[key], cal)
            model.summarize(q)
        for tag, r in z["signal"].items():
            sc = z["results"][tag]["all"]["scores"]
            if (
                sc["B"] != alarms[stage]["results"][tag]["all"]["scores"]["P"]
                or sc["C"] != z["transfer"]["results"][tag]["all"]["scores"]["P"]
            ):
                raise ValueError("different component score")
            z["checks"]["extra_" + tag] = r["P"]["net"] > 0 and z["loss"][tag]["passed"]
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_latchtransfer"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        first_print=model.earliest(panel, results),
    )
    return out


if __name__ == "__main__":
    run(build)
