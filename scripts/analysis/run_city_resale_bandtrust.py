"""Compare record confirmations at the same origin, direction and magnitude."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import TRAIN
from .city_fold_harness import run
from .city_resale_bandtrust import passes, replay, scoring
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_resale_bandtrap import PARENT as LEDGER
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bandpolicy-20261214-v1.json"
PARENT_SHA = "6ec91c806ee5eb8fd1be078a94f6a67926b36d296dbef0e1270d4f4a1fc1a26c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDTRUST_PROTOCOL_20261214.md"
PROTOCOL_SHA = "23f3a6b5e3b3acb14965e7fa366e957a1f00261b4883eac43ac732021d11dd34"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    ledger = json.loads(_verified(OUTPUT_ROOT / LEDGER, doc["inputs"][LEDGER]))
    bands = sizes(doc, books)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = {}
    for s, src in ledger["publication_proxy"].items():
        ids = {k: g for g, q in proxy.items() for k in q[s]["windows"][-1]["cities"]}
        small = {k: str(i) for i, group in enumerate((CITIES_NEW, NEW)) for k in group}
        clock = {w["origin"]: w for w in proxy["primary"][s]["windows"]}
        forecasts = {}
        stats = {}
        for name, base in {**src["results"], **src["transfer"]}.items():
            data = base["all"]["audit"]["ledger"]
            if name in ("primary", "external"):
                index = {w["origin"]: w["cities"] for w in forecasts["joint"]}
                rows = []
                for t, cities in data:
                    if t in index:
                        cs = {k: index[t][k] for k in cities}
                    else:
                        cs = {}
                        for k, (_, a) in cities.items():
                            c = clock[t]["cities"][k]
                            if c["forecast_pct"]["N"] != a:
                                raise ValueError("early call changed")
                            side = c["forecast_sign"]["N"]
                            cs[k] = {
                                "side": side,
                                "hit": int(side == c["observed_sign"]),
                                "error": abs(a - c["observed_pct"]),
                                "feature": None,
                                "prob": None,
                            }
                    rows.append({"origin": t, "cities": cs})
            else:
                extra = name == "market16"
                windows = (
                    join(proxy, s)
                    if name == "joint"
                    else markets[name]["primary"][s]["windows"]
                )
                combined = {
                    w["origin"]: {**clock[w["origin"]], "cities": w["cities"]}
                    for w in windows
                }
                rows = replay(
                    data,
                    combined,
                    books[extra],
                    bands[extra],
                    small if extra else ids,
                    set(small.values()) if extra else TRAIN,
                )
                forecasts[name] = rows
            stats[name] = {
                k: scoring(seq, base[k]["scores"]["A"])
                for k, seq in (("all", rows), ("recent", rows[-70:]))
            }
        result[s] = {
            "results": stats,
            "checks": {k: passes(p) for k, p in stats.items()},
        }
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bandtrust"
    )


if __name__ == "__main__":
    run(build)
