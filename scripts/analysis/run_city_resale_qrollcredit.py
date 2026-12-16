"""Test the known two-month credit carry while prices still support the baseline."""

import json

from .city_barometer import CITIES_NEW, NEW
from .city_credit import schedule
from .city_five_panels import SCENARIOS
from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_qrollcredit import PAIRS, apply, audit, monthly, stamps
from .city_resale_qshadow import replay
from .city_resale_rebase import COHORTS
from .run_city_credit import AS_OF, CREDIT
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_resale_localbreak import frozen
from .run_city_resale_qshadow import subgroup
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_vetoshare import check

PARENT = "city-resale-qshadow-20261215-v1.json"
PARENT_SHA = "a3e0ca2429762f1597e7c1dd33a7f31b3b13f4c7cdd3eb1ca18903ad14dbf14e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_QROLLCREDIT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "bbf0755afa233fc695853826cb820baf3e146a277c623b0f6fcd4252de8d5bd3"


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
        seq = apply(rows, clocks[s])
        stats = {}
        for tag, batch in (("all", seq), ("recent", seq[-70:])):
            z = summarize(batch, PAIRS)
            prior = doc["publication_proxy"][s]["results"][key][tag]["scores"]
            if any(z["scores"][arm] != prior[arm] for arm in "NJ"):
                raise ValueError("changed J control")
            z["audit"] = audit(batch)
            stats[tag] = z
        results[s]["results"][key] = stats
        core = key in ("joint", "primary")
        results[s]["checks"][key] = check(stats, core) and (
            not core or stats["all"]["audit"]["outside"] > 0
        )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_qrollcredit"
    )
    out["credit_comparison"] = {s: monthly(info, cal) for s, info in clocks.items()}
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
