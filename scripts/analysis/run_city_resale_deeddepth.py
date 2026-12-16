"""A cross-city check on the magnitude effect of easing resale restrictions."""

from . import city_resale_deeddepth as model
from .city_fold_harness import run
from .city_resale_deedopen import records
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-deedopen-20261216-v1.json"
PARENT_SHA = "e4f47fdecba7ab69b38e0cf0dd356b986a85943cde4e4f2bef1b53776d11b9af"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEEDDEPTH_PROTOCOL_20261216.md"
PROTOCOL_SHA = "0c671234c5a6045e5d53f4c2c17d538f220b51ccb2361e38a5b692a9f71452cf"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    panel = read(doc, PANEL)
    items = model.events(doc, [r for r in records(doc) if not r["years"]])
    actual = min(r["retrieved"] for r in items)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= actual[:10]:
            raise ValueError("review acquisition")
        z = results[stage] = {}
        for mode, lag in (("public", 0), ("delay", 7)):
            plan = model.collect(g, items, lag)
            z[mode] = model.report(g, plan)
            for key, stats in z[mode].items():
                for period in ("all", "recent"):
                    prior = doc["publication_proxy"][stage]["results"][key][period][
                        "scores"
                    ]["A"]
                    if stats[period]["A"] != prior or any(
                        v["directional_n"] != prior["directional_n"]
                        for v in stats[period].values()
                    ):
                        raise ValueError("unmatched coverage or benchmark")
        z["checks"] = {
            "new_period": False,
            "direction": all(
                s[p]["P"]["hits"] > s[p]["A"]["hits"]
                and s[p]["P"]["mae_pp"] <= s[p]["A"]["mae_pp"]
                for s in z["public"].values()
                for p in ("all", "recent")
            ),
        }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_deeddepth"
    )
    out.update(post_hoc=True, independent_city_verified=False, policy_retrieved=actual)
    return out


if __name__ == "__main__":
    run(build)
