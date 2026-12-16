"""Frozen P/L benchmark and same-count counterfactuals for every operating pool."""

from collections import Counter

from .city_direction import direction
from .city_direction_metrics import hit, scores
from .city_fold_harness import run
from .city_resale_shockproof import sensitivity
from .city_resale_slottrade import ARMS, budget, replay
from .city_reversal_metrics import paired
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_twincycle import combine

PARENT = "city-resale-termbox-20261215-v1.json"
PARENT_SHA = "00941a966689a233a90314600dca8c6585a6bdc2d8a1f5b9106de46c5e54e5c2"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SLOTTRADE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "51b21165a2260cc942d3539d729150976ec53f3b8b2dae595be9e876db5e14db"


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cs),
        "months": len(seq),
        "budget": budget(seq),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
    }


def standalone(c):
    fs = c["forecast_pct"] | c["standalone"]
    return {
        **c,
        "forecast_pct": fs,
        "forecast_sign": {a: direction(v) for a, v in fs.items()},
    }


def report(tape, members, prior, rerank=False):
    seq = [
        {
            **w,
            "cities": {
                k: standalone(w["cities"][k]) if rerank else w["cities"][k]
                for k in members
            },
        }
        for w in tape
    ]
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "last32": summary(seq[-32:]),
    }
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][a] != prior[tag]["scores"][a] for a in "NL"):
            raise ValueError("different benchmark")
    monthly: Counter[str] = Counter()
    years: Counter[str] = Counter()
    for w in seq:
        v = sum(int(hit(c, "P")) - int(hit(c, "L")) for c in w["cities"].values())
        monthly[w["origin"]] = v
        years[w["origin"][:4]] += v
    z["stress"] = {
        "without_origin": monthly.total() - max([0, *monthly.values()]),
        "without_year": years.total() - max([0, *years.values()]),
        "two_months": sensitivity(seq, "P-L")["two_months"][0],
    }
    return z


def passes(z, operating):
    m = z["all"]["moves"]
    return gate(z, False) and (
        not operating
        or (
            all(m["P"]["net"] > m[a]["net"] for a in "XQY")
            and min(z["stress"].values()) > 0
        )
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("unexpected actual windows")
    cal, _ = sources(doc, books)
    prices, _ = combine(doc, books, cal)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(
            g["windows"], g["groups"], cal, prices, {"initial": 2, "revision": 1}[s]
        )
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in ("primary", "joint", "market16"):
                out["checks"][k] = passes(z, k != "primary")
        direct = report(
            tape[19:], g["groups"]["other48"], g["results"]["other48"], True
        )
        out["standalone48"] = direct
        out["checks"]["standalone48"] = passes(direct, True)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_slottrade"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
