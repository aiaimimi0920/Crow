"""Frozen as-of comparison of two distinct sources of lending and sales news."""

from . import city_resale_fundcheck as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-provident-20261216-v1.json"
PARENT_SHA = "6a0f00347bc277a2f2efef3de78c31efc016cddf55c74227bb9d3a2462273c3a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDCHECK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "3dcd5efe067ecd975f77d16fa45b3b24ec69b2bb30fa31b0fc87c55ce78a740f"
VOLUME = "city-resale-ninebreadth-20261216-v1.json"


def study(g, cal, volume, fund):
    tape = model.replay(g, volume, fund)
    z = score(g, tape, cal)
    for k in ("primary", "other48", "market16"):
        for p in ("all", "recent"):
            ref = volume["results"][k][p]["scores"]["B"]
            if ref != z["results"][k][p]["scores"]["D"]:
                raise ValueError("unmatched volume baseline")
        totals = z["signal"][k]["support"] = model.audit(tape, g["groups"][k])
        if totals["all"]["net"] != z["audit"][k]["P"]["net"]:
            raise ValueError("unmatched monthly totals")
        z["checks"][k + "_support"] = all(
            totals["all"][a] > 0 for a in ("outside", "confirmed", "drop_best")
        )
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review acquisition boundary")
    cal, _ = sources(doc, books)
    volumes = read(doc, VOLUME)
    results = {}
    for stage, g in read(doc, PANEL).items():
        fund = doc["publication_proxy"][stage]
        z = results[stage] = study(g, cal, volumes[stage], fund)
        z["delay"] = study(g, cal, volumes[stage], fund["delay"])
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fundcheck"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        first_fund_retrieval=doc["first_fund_retrieval"],
    )
    return out


if __name__ == "__main__":
    run(build)
