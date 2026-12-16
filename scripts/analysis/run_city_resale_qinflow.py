"""Run the same-origin sales-flow study on the five frozen panels."""

import json
from datetime import date

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_barometer import CITIES_NEW, NEW
from .city_five_panels import SCENARIOS
from .city_fold_harness import project, run
from .city_paired_study import summarize
from .city_resale_qcooling import passes
from .city_resale_qinflow import PAIRS, audit, demand, replay, reports_used
from .city_resale_rebase import COHORTS
from .city_sales import FIELDS, calendar
from .run_city_regime import _verified
from .run_city_resale_funddiff import load
from .run_city_resale_localbreak import frozen
from .run_city_resale_pipeline import supplies
from .run_city_resale_sizesort import sizes
from .run_city_resale_stockload import inventory
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_vetoshare import subset

PARENT = "city-resale-qcooling-20261215-v1.json"
PARENT_SHA = "56857dfabc39bf7f0f5ee669e6cc3d9adbcd9f89055789da35603e6b0912625f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_QINFLOW_PROTOCOL_20261215.md"
PROTOCOL_SHA = "d030fcb6b6c81153b03e2edbdfd59986842b30c5f6f0466bbd48814f26169c08"
GAP = "city-pressure-gap-20261213-v1.json"


def clocks(doc):
    rows = supplies(doc)
    homes, start = inventory(doc, rows)
    loans, end = load(doc, rows)
    base = json.loads(_verified(OUTPUT_ROOT / GAP, doc["inputs"][GAP]))["sales_sources"]
    cal = calendar(base, "publication_proxy")
    amounts = {}
    for r in rows:
        t = r["observation_month"]
        if t == "2013-03":
            continue
        ref = cal[date.fromisoformat(t + "-01")][1]
        if any(ref[k] != r[k] for k in (*FIELDS, "public_by_day", "snapshot_sha256")):
            raise ValueError("different sales edition")
        amounts[t] = tuple(v[1] if v else None for v in (homes[t][1], loans[t][1]))
    finance = json.loads(_verified(SCENARIOS, doc["inputs"][SCENARIOS.name]))[
        "publication_proxy"
    ]["primary"]
    return {
        s: {
            w["origin"]: (w, demand(cal, amounts, w["issued_on"], w["votes"]["S"]))
            for w in finance[s]["windows"]
            if w["origin"] >= "2013-05-12"
        }
        for s in ("initial", "revision")
    }, min(start, end, doc["news_available_at"])


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    clock, first = clocks(doc)
    groups = [cs for g in COHORTS.values() for cs in g.values()]
    bands = sizes(doc, books)
    results = {s: {"results": {}, "checks": {}} for s in clock}
    main = {}
    for s, key, rows, _, _ in frozen(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= first[:10]:
            raise ValueError("review retrieval overlap")
        if key in ("primary", "external"):
            seq = subset(main[s], rows)
            for w in seq:
                if w["origin"] >= main[s][0]["origin"]:
                    break
                for k, c in w["cities"].items():
                    w["cities"][k] = project(
                        c, dict.fromkeys("NJEBAMLPT", c["forecast_pct"]["N"])
                    )
        else:
            small = key == "market16"
            seq = replay(
                rows,
                books[small],
                books[not small],
                bands[small],
                (CITIES_NEW, NEW) if small else groups,
                clock[s],
            )
            if key == "joint":
                main[s] = seq
        stats = {}
        for tag, batch in (("all", seq), ("recent", seq[-70:])):
            z = summarize(batch, PAIRS)
            ref = doc["publication_proxy"][s]["results"][key][tag]
            if any(z["scores"][a] != ref["scores"][a] for a in "NJE"):
                raise ValueError("changed E comparison")
            z["audit"] = {
                p: audit(batch, *p.split("-")) for p in ("B-J", "B-N", "T-B", "E-J")
            }
            if tag == "all":
                z["actions"] = reports_used(batch, clock[s])
            stats[tag] = z
        results[s]["results"][key] = stats
        results[s]["checks"][key] = passes(stats, "B", key in ("primary", "joint"))
    if any(len(v["results"]) != 5 for v in results.values()):
        raise ValueError("missing panel")
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_qinflow")
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
