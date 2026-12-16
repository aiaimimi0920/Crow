"""Rebuild both issue clocks and evaluate fixed-budget city swaps."""

from .city_deed_limit import TRAIN
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_rankbudget import evaluate, replay, subset
from .run_city_resale_peakcover import panels
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-peakspread-20261214-v1.json"
PARENT_SHA = "6bbe599a4827af978e00ef0ad81148ba05682677bf0f5d30e06d169a995a1c38"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RANKBUDGET_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0229af162450ddd7f3179051d8b839bdcf53b0089c479d8c055d6d1953f3bbe1"


def experiments(doc, proxy, markets, books):
    pair = calendars(doc, books)
    data = {(s, key): rows for s, key, rows, _, _ in panels(doc, proxy, markets, books)}
    for s in ("initial", "revision"):
        train = {k for g in TRAIN for k in proxy[g][s]["windows"][0]["cities"]}
        small = data[s, "market16"]
        keys = set(small[0]["cities"])
        if len(train) != 36 or len(keys) != 16:
            raise ValueError("unexpected training panel")
        main = data[s, "joint"]
        seq = replay(main, pair[0], small, keys, pair[1])
        yield s, "joint", seq
        index = {w["origin"]: w for w in seq}
        for key in ("primary", "external"):
            yield s, key, subset(data[s, key], index)
        yield s, "market52", replay(data[s, "market52"], pair[0], small, keys, pair[1])
        yield s, "market16", replay(small, pair[1], main, train, pair[0])


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results = {}
    for s, key, seq in experiments(doc, proxy, markets, books):
        z = evaluate(seq, doc["publication_proxy"][s]["results"][key])
        group = results.setdefault(s, {"results": {}, "checks": {}})
        group["results"][key] = z
        group["checks"][key] = all(z["gates"].values())
    return receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_rankbudget"
    )


if __name__ == "__main__":
    run(build)
