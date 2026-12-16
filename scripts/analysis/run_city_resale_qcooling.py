"""Reproduce the credit disagreement control before moving its start date."""

import json

from .city_barometer import CITIES_NEW, NEW
from .city_credit import schedule
from .city_five_panels import SCENARIOS
from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_qcooling import PAIRS, apply, passes, study
from .city_resale_qrollcredit import stamps
from .city_resale_qshadow import replay
from .city_resale_rebase import COHORTS
from .run_city_credit import AS_OF, CREDIT
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_resale_localbreak import frozen
from .run_city_resale_qshadow import subgroup
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-qrollcredit-20261215-v1.json"
PARENT_SHA = "7766a72d0395b305401de8f15f37b4ca094f12791cae22d9de80e2dc11f9eb37"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_QCOOLING_PROTOCOL_20261215.md"
PROTOCOL_SHA = "78e42d223c9cff34fa5b2b506dcd1561ba11c33466449bb18a159a2785cf29d6"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results = {s: {"results": {}, "checks": {}} for s in ("initial", "revision")}
    finance = json.loads(_verified(SCENARIOS, doc["inputs"][SCENARIOS.name]))[
        "publication_proxy"
    ]["primary"]
    credit = json.loads(_verified(CREDIT, doc["inputs"][CREDIT.name]))["sources"]
    cal = schedule(credit, AS_OF, "publication_proxy")
    clocks = {}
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
            if key == "joint":
                clocks[s] = stamps(seq, meta, cal)
        panels[s, key] = seq
    if len(panels) != 10:
        raise ValueError("missing edition")
    for (s, key), rows in panels.items():
        seq = apply(rows, clocks[s], cal)
        stats = {}
        for tag, batch in (("all", seq), ("recent", seq[-70:])):
            z = summarize(batch, PAIRS)
            prior = doc["publication_proxy"][s]["results"][key][tag]["scores"]
            if any(z["scores"][arm] != prior[arm] for arm in "NJD"):
                raise ValueError("changed J control")
            z["audit"] = {
                p: study(batch, *p.split("-"))
                for p in ("D-J", "B-J", "B-N", "E-J", "E-N")
            }
            stats[tag] = z
        results[s]["results"][key] = stats
        core = key in ("joint", "primary")
        for arm in "BE":
            results[s]["checks"][key + "_" + arm] = passes(stats, arm, core)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_qcooling"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
