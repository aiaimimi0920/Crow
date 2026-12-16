"""Use verified split-cycle events, not ex-post accuracy, as timing data."""

from .city_fold_harness import run
from .city_resale_splitwave import PAIRS, replay, timeline
from .city_reversal_metrics import paired
from .run_city_resale_askpress import evaluate
from .run_city_resale_leaderfreeze import wins
from .run_city_resale_lowecho import baselines
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-splitcycle-20261215-v2.json"
PARENT_SHA = "db10ba3cd0dcfe86755b8d810f21f81abc3dfa41e52988961e0e3db3a89599d0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SPLITWAVE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "0fc453636e1693f0cc24a4c9e58c3fcd01ba2671658511f2e1f1836719b556b9"


def study(seq, tape, prior):
    z = evaluate(seq, tape, PAIRS, "P", "L", "LBNJK", "")
    for tag in ("all", "recent"):
        a = z[tag]
        if any(a["scores"][k] != prior[tag]["scores"][k] for k in "LBNJK"):
            raise ValueError("different baseline")
        for key in ("gained", "lost"):
            if a["pairs"]["P-L"][key] != sum(a["pairs"][x + "-L"][key] for x in "CO"):
                raise ValueError("incorrect partition")
    z["without_2019"] = paired(
        [c for w in seq if w["origin"][:4] != "2019" for c in w["cities"].values()],
        "P",
        "L",
    )
    z["without_bj_sz"] = paired(
        [c for w in seq for k, c in w["cities"].items() if k not in ("北京", "深圳")],
        "P",
        "L",
    )
    return z


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results: dict[str, dict] = {}
    panels = {(s, k): rows for s, k, rows, _ in baselines(doc, proxy, markets, books)}
    for s, g in doc["publication_proxy"].items():
        refs = g["results"]
        sources = {
            k: timeline(panels[s, k], books[k == "market16"], refs[k]["ledger"])
            for k in ("joint", "market52", "market16")
        }
        result = results[s] = {"checks": {}, "results": {}}
        checks = result["checks"]
        for key, prior in refs.items():
            src = sources.get(key, sources["joint"])
            control = sources["market52" if key == "market16" else "market16"][1]
            seq, tape = replay(panels[s, key], src, control)
            z = result["results"][key] = study(seq, tape, prior)
            if key in ("primary", "joint"):
                checks[key] = z["passes"]
                checks[key + "_other_years"] = wins(z["without_2019"])
            if key == "joint":
                checks["without_bj_sz"] = wins(z["without_bj_sz"])
            if key in ("external", "market16"):
                checks[key] = wins(z["all"]["pairs"]["P-L"])
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_splitwave"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
