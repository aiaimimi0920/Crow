"""Compare affordable alert lists before considering any forecast override."""

from .city_fold_harness import run
from .city_resale_leaderfreeze import episodes
from .city_resale_lowblend import PAIRS, alerts, qualifies, replay
from .city_resale_lowpivot import replay as previous
from .city_reversal_metrics import paired
from .run_city_resale_askpress import evaluate
from .run_city_resale_leaderfreeze import wins
from .run_city_resale_lowecho import baselines
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-lowpivot-20261215-v1.json"
PARENT_SHA = "cfd009d01d49d245b60cd559681ef0db73b5ed73f3027231823a29f5c6f38c47"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOWBLEND_PROTOCOL_20261215.md"
PROTOCOL_SHA = "213aeaa485e37c39107684ca8a8ae4a039b2f1775ac3170cb445efbac84e81c5"


def study(seq, tape, prior, full):
    z = evaluate(seq, tape, PAIRS, "P", "L", "LBNJK", "")
    for tag in ("all", "recent"):
        panel = z[tag]
        if any(panel["scores"][a] != prior[tag]["scores"][a] for a in "LBNJK"):
            raise ValueError("different paired scores")
    z["episodes"] = episodes(tape, "P")
    if full:
        z["alerts"] = {}
        for tag, n in (("all", len(seq)), ("recent", 70), ("last32", 32)):
            days = [w["origin"] for w in seq[-n:]]
            z["alerts"][tag] = {}
            for seats in (1, 3):
                info = alerts(days, tape, seats)
                orig = prior["alerts"][tag][str(seats)]
                if any(info[k] != orig[k] for k in ("slots", "S", "W", "U")):
                    raise ValueError("different single-method controls")
                z["alerts"][tag][seats] = info
        z["alert_pass"] = qualifies(z["alerts"])
    return z


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results = {}
    index = {}
    ranks = {}
    for s, key, rows, cal in baselines(doc, proxy, markets, books):
        full = key in ("joint", "market52", "market16")
        prior = doc["publication_proxy"][s]["results"][key]
        _, records, lookup = previous(rows, cal, None if full else index[s])
        if records != prior["ledger"]:
            raise ValueError("different prior opportunities")
        seq, tape, choices = replay(rows, records, None if full else ranks[s])
        if key == "joint":
            index[s] = lookup
            ranks[s] = choices
        z = study(seq, tape, prior, full)
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        checks = g["checks"]
        if key in ("primary", "joint"):
            checks[key] = z["passes"]
        if key == "joint":
            z["without_bj_sz"] = paired(
                [
                    c
                    for w in seq
                    for k, c in w["cities"].items()
                    if k not in ("北京", "深圳")
                ],
                "P",
                "L",
            )
            checks["without_bj_sz"] = wins(z["without_bj_sz"])
            for tag in ("all", "recent"):
                h = z[tag]["scores"]
                checks[tag + "_controls"] = all(
                    h["P"]["hits"] > h[a]["hits"] for a in "DRFGI"
                )
        if key in ("external", "market16"):
            checks[key] = wins(z["all"]["pairs"]["P-L"])
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_lowblend"
    )
    out.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        alert_passed=all(
            g["results"][k]["alert_pass"]
            for g in results.values()
            for k in ("joint", "market16")
        ),
    )
    return out


if __name__ == "__main__":
    run(build)
