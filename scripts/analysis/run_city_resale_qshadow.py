"""Verify Q and replay prospective risk alerts on the same clocks."""

import json

from .city_barometer import CITIES_NEW, NEW
from .city_five_panels import SCENARIOS
from .city_fold_harness import project, run
from .city_paired_study import summarize
from .city_resale_qshadow import PAIRS, audit, replay
from .city_resale_rebase import COHORTS
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_resale_localbreak import frozen
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_vetoshare import check, subset

PARENT = "city-resale-rollmargin-20261215-v1.json"
PARENT_SHA = "2e9808e549e2b84a23b47f7f4d243479e10d64f0696c7711601bab016496d393"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_QSHADOW_PROTOCOL_20261215.md"
PROTOCOL_SHA = "9c09fd1c377658042a15f85c95938c78e28a86df208480e4c27d4c2ac9e9bc59"


def subgroup(main, rows):
    seq = subset(main, rows)
    for w in seq:
        if w["origin"] >= main[0]["origin"]:
            break
        for k, c in w["cities"].items():
            f = dict.fromkeys("NJBFHPR", c["forecast_pct"]["N"])
            w["cities"][k] = {**project(c, f), "eligible": False}
    return seq


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results = {s: {"results": {}, "checks": {}} for s in ("initial", "revision")}
    finance = json.loads(_verified(SCENARIOS, doc["inputs"][SCENARIOS.name]))[
        "publication_proxy"
    ]["primary"]
    bands = sizes(doc, books)
    groups = [cs for g in COHORTS.values() for cs in g.values()]
    panels = {}
    for s, key, rows, _, _ in frozen(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= doc["news_available_at"][:10]:
            raise ValueError("review retrieval overlap")
        if key in ("primary", "external"):
            seq = subgroup(panels[s, "joint"], rows)
        else:
            small = key == "market16"
            source = None
            if key == "joint":
                meta = {w["origin"]: w for w in finance[s]["windows"]}
                source = {
                    w["origin"]: (w["cities"], meta[w["origin"]])
                    for w in join(proxy, s)
                }
            seq = replay(
                rows,
                books[small],
                books[not small],
                bands[small],
                (CITIES_NEW, NEW) if small else groups,
                source,
            )
        panels[s, key] = seq
    if len(panels) != 10:
        raise ValueError("missing edition")
    for (s, key), seq in panels.items():
        stats = {}
        for tag, batch in (("all", seq), ("recent", seq[-70:])):
            z = summarize(batch, PAIRS)
            prior = doc["publication_proxy"][s]["results"][key][tag]["scores"]
            if any(z["scores"][arm] != prior[arm] for arm in "NJ"):
                raise ValueError("changed J control")
            z["audit"] = audit(batch)
            stats[tag] = z
        results[s]["results"][key] = stats
        results[s]["checks"][key] = check(stats, key in ("joint", "primary"))
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_qshadow")
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
