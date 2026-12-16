"""Test one preregistered signal against A under the existing publication clock."""

from . import city_resale_sellonce as model
from . import run_city_beijing_owner_quote as weekly
from .city_fold_harness import run
from .city_resale_gjshift import replay
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-selltape-20261216-v1.json"
PARENT_SHA = "ce0fb39f73b9f8c58645de110e7509350497f3eb7960cfbde3e1d89564033f51"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SELLONCE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "11de10de43d2dd666f768a3721853aff670687869a002cc6f30c9693c2ffb746"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    signals = model.prepare(
        [w["origin"] for w in panel["initial"]["windows"]], doc["signals"]
    )
    stamp = min(
        doc["first_retrieval"][:10],
        min(str(r["checked"]) for r in weekly.load().values() if "checked" in r),
    )
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp:
            raise ValueError("review real availability")
        z = results[stage] = score(g, replay(g, signals), cal)
        z["raw_weekly_changes"] = model.raw(g, signals)
        for tag in z["signal"]:
            s = z["results"][tag]["all"]["scores"]
            z["checks"]["extra_" + tag] = all(
                s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                for a in "BCD"
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_sellonce"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        signals=signals,
        first_retrieval_day=stamp,
    )
    return out


if __name__ == "__main__":
    run(build)
