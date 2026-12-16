"""Replay the frozen L and local early forecasts on the same issue clocks."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_era import EXTRA, PEERS
from .city_resale_flatrelay import passes, replay, study
from .run_city_regime import _verified
from .run_city_resale_flatbase import PARENT as FILL
from .run_city_resale_flatfill import PARENT as SHOCK
from .run_city_resale_flatfill import early, sources
from .run_city_resale_lowecho import baselines
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-flatbase-20261215-v1.json"
PARENT_SHA = "055f67d9bf65cd106da968cd876e74bd5b9080ee95e7dc17c434ed4d51b1be2e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FLATRELAY_PROTOCOL_20261215.md"
PROTOCOL_SHA = "def5e3f88bb369aa6a5455fda56747607b4108ad84f8d625426ef0bc228a238b"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, extra = sources(doc, books)
    fill, shock = [
        json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
            "publication_proxy"
        ]
        for name in (FILL, SHOCK)
    ]
    results: dict[str, dict] = {}
    for s, key, rows, _ in baselines(doc, proxy, markets, books):
        lag = {"initial": 2, "revision": 1}[s]
        group = results.setdefault(s, {"checks": {}, "results": {}})
        prior = fill[s]["results"]
        z = study(replay(rows, cal, lag), prior[key])
        group["results"][key] = z
        if key != "market52":
            group["checks"][key] = passes(z, key in ("joint", "primary"))
        if key != "primary":
            continue
        z["retained_N"] = shock[s]["results"][key]["all"]["scores"]["N"]
        old = early(rows, extra[s]["windows"], cal, lag)
        for tag, pool in (("early31", EXTRA), ("early13", PEERS)):
            batch = [
                {**w, "cities": {k: cs[k] for k in pool}}
                for w, cs in zip(rows[:19], old, strict=True)
            ]
            group["results"][tag] = study(replay(batch, cal, lag), prior[tag])
    if set(results) != {"initial", "revision"} or any(
        len(g["results"]) != 7 or len(g["checks"]) != 4 for g in results.values()
    ):
        raise ValueError("incomplete panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_flatrelay"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
