"""Replay same-report prices on the locked panels and score each city separately."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_paired_study import summarize
from .city_resale_modelclash import stress
from .city_resale_twinprice import DIGEST, PAIRS, SOURCE, replay, reports, schedule
from .run_city_regime import _verified
from .run_city_resale_bargain import PARENT as CLOCK
from .run_city_resale_bargain import baselines
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-szview-20261215-v1.json"
PARENT_SHA = "c169fcb9a5c42b4af557897b3fc73d818bdf678256655f891077402b1c0f88c6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TWINPRICE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "8c215317e1692034c930bad5e0bfefc65994aa283d4e2f67e2134f1622a61b17"


def evaluate(rows, ledger):
    return {
        "all": summarize(rows, PAIRS),
        "recent": summarize(rows[-70:], PAIRS),
        "stress": stress(rows, "B", "F"),
        "ledger": ledger,
    }


def passes(stats, city=False):
    z = stats["all"]
    for a in "F" if city else "FNJK":
        p = "B-" + a
        if any(v[p]["hit_delta_pp"][0] <= 0 for v in z["intervals"].values()):
            return False
        for t in ("all", "recent"):
            pair = stats[t]["pairs"][p]
            if pair["net"] <= 0 or pair["mae_delta_pp"] > 0:
                return False
    if not city:
        return True
    s = stats["stress"]
    return min(s["spaced"], s["drop_two"]) > 0 and all(
        s["net"] > z["pairs"][a + "-F"]["net"] for a in "SADVPZR"
    )


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, SOURCE: DIGEST})
    prior = json.loads(_verified(OUTPUT_ROOT / CLOCK, doc["inputs"][CLOCK]))
    base = {**doc, "publication_proxy": prior["publication_proxy"]}
    rs = reports()
    calendars = {
        s: schedule(proxy["primary"][s]["windows"], rs) for s in ("initial", "revision")
    }
    results = {}
    for s, key, rows, restored, _ in baselines(base, proxy, markets, books):
        if rows[-1]["issued_on"] >= min(r["acquired"] for r in rs)[:10]:
            raise ValueError("review retrieval overlap")
        seq, ledger = replay(rows, restored, calendars[s])
        stats = evaluate(seq, ledger)
        previous = doc["publication_proxy"][s]["results"][key]
        if any(
            stats[t]["scores"][k] != previous[t]["scores"][k]
            for t in ("all", "recent")
            for k in "NJFK"
        ):
            raise ValueError("different controls")
        g = results.setdefault(s, {"results": {}, "cities": {}, "checks": {}})
        g["results"][key] = stats
        if key in ("primary", "joint"):
            g["checks"][key] = passes(stats)
        if key == "joint":
            for city in ("北京", "深圳"):
                one = [{**w, "cities": {city: w["cities"][city]}} for w in seq]
                separate = evaluate(one, [r for r in ledger if r["city"] == city])
                if separate["all"]["pairs"] != stats["all"]["by_city"][city]:
                    raise ValueError("different city totals")
                g["cities"][city] = separate
                g["checks"][city] = passes(separate, True)
    if len(results) != 2 or any(
        len(g["results"]) != 5 or len(g["checks"]) != 4 for g in results.values()
    ):
        raise ValueError("incomplete price panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_twinprice"
    )
    out.update(news_available_at=max(r["acquired"] for r in rs))
    return out


if __name__ == "__main__":
    run(build)
