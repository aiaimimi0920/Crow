"""Compare viewing signals against locked J, N and volume-credit K forecasts."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_modelclash import stress
from .city_resale_showing import (
    ACQUIRED,
    DIGEST,
    PAIRS,
    SOURCE,
    assign,
    records,
    replay,
)
from .run_city_regime import _verified
from .run_city_resale_peakcover import panels
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-qlocal-20261215-v1.json"
PARENT_SHA = "6ec0eb30fd1cc8afb692fcce3372f521ccf0c7b91f10b02cc653ff6c68a7ce27"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SHOWING_PROTOCOL_20261215.md"
PROTOCOL_SHA = "fd8af94f763d7bd7d0b24eee7de9fac278c70f12c8b774f3e887e75c1b988d7d"
PEAK = "city-resale-peakcover-20261214-v1.json"


def study(seq, ledger, ref, old):
    stats = {"ledger": ledger}
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        z = summarize(batch, PAIRS)
        if (
            any(z["scores"][a] != ref[tag]["scores"][a] for a in "JN")
            or z["scores"]["K"] != old[tag]["scores"]["K"]
        ):
            raise ValueError("changed viewing baseline")
        stats[tag] = z
    stats["stress"] = {k: stress(seq, "B", k) for k in "JNK"}
    return stats


def check(stats):
    for k in "JNK":
        p = "B-" + k
        v = stats["stress"][k]
        if min(v["spaced"], v["drop_two"]) <= 0:
            return False
        if any(
            z[p]["hit_delta_pp"][0] <= 0 for z in stats["all"]["intervals"].values()
        ):
            return False
        for tag in ("all", "recent"):
            result = stats[tag]["pairs"][p]
            if result["net"] <= 0 or result["mae_delta_pp"] > 0:
                return False
    return True


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, SOURCE: DIGEST})
    baseline = json.loads(_verified(OUTPUT_ROOT / PEAK, doc["inputs"][PEAK]))[
        "publication_proxy"
    ]
    news = records()
    results = {}
    for s, key, rows, _, _ in panels(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= min(ACQUIRED, doc["news_available_at"])[:10]:
            raise ValueError("review retrieval overlap")
        # All groups use the full 175-issue clock, never reassign an older
        # article to the first month of a shorter panel.
        all_rows = proxy["primary"][s]["windows"]
        day = {w["origin"]: w["issued_on"] for w in all_rows}
        if any(day[w["origin"]] != w["issued_on"] for w in rows):
            raise ValueError("unmatched issue calendar")
        seq, ledger = replay(rows, assign(all_rows, news), assign(all_rows, news, True))
        stats = study(
            seq,
            ledger,
            doc["publication_proxy"][s]["results"][key],
            baseline[s]["results"][key],
        )
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = stats
        if key in ("primary", "joint"):
            g["checks"][key] = check(stats)
        if key == "joint":
            z = stats["all"]["by_city"]["深圳"]["B-J"]
            g["checks"]["shenzhen"] = z["net"] > 0 and z["mae_delta_pp"] <= 0
    if len(results) != 2 or any(
        len(g["results"]) != 5 or len(g["checks"]) != 3 for g in results.values()
    ):
        raise ValueError("incomplete viewing panel")
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_showing")
    out.update(news_available_at=ACQUIRED, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
