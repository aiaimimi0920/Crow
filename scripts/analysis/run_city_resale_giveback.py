"""Evaluate the previous-quarter riser cohort on the locked L and N calls."""

import json
from collections import Counter
from math import fsum

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_direction_metrics import hit, scores
from .city_fold_harness import run
from .city_resale_distill_score import separated
from .city_resale_giveback import ARMS, replay
from .city_resale_shockproof import sensitivity
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_localrank import PARENT as TREES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-daybound-20261215-v1.json"
PARENT_SHA = "2e1da4f5aaa87bddc22ddff0d9230baf720d7fc279f96dfced7424abf0c8b46a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_GIVEBACK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "3b14fec42f2ff29239471ac90d9517dab057e94d2acc6a8115ae96551046f901"


def equal_slots(w):
    pool = [c for c in w["cities"].values() if c["eligible"]]
    if not pool:
        return 0
    n = sum(c["forecast_sign"]["P"] < 0 for c in pool)
    return n * sum(-c["observed_sign"] for c in pool) / len(pool)


def opportunity(seq):
    counts: Counter[str] = Counter()
    pools: dict[str, Counter] = {k: Counter() for k in ("donors", "market16")}
    for w in seq:
        for k, c in w["cities"].items():
            if c["forecast_sign"]["L"] <= 0:
                continue
            counts["bullish"] += 1
            if c["eligible"]:
                counts["eligible"] += 1
            if c["observed_sign"] >= 0:
                continue
            counts["missed"] += 1
            if not c["available"]:
                counts["no_history"] += 1
            if not c["eligible"]:
                continue
            counts["eligible_missed"] += 1
            if c["slow"]:
                counts["slow_missed"] += 1
            for tag, tally in pools.items():
                votes = w["votes"][tag]
                tally[votes.get(k, votes["all"])["state"]] += 1
    return {"counts": dict(counts), "states": {k: dict(v) for k, v in pools.items()}}


def changed(c, arm):
    return c["forecast_sign"][arm] != c["forecast_sign"]["L"]


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in rows if changed(c, a)], a, "L") for a in ARMS},
        "opportunity": opportunity(seq),
        "equal_expected_net": fsum(map(equal_slots, seq)),
    }


def stress(seq):
    moves = [
        (k, w["origin"], c)
        for w in seq
        for k, c in w["cities"].items()
        if changed(c, "P")
    ]
    return {
        "spaced": separated(seq, "P")["net"],
        "two_months": sensitivity(seq, "P-L")["two_months"][0],
        "without_bj": paired([c for k, _, c in moves if k != "北京"], "P", "L")["net"],
        "without_last_five": paired(
            [c for _, t, c in moves if t < seq[-5]["origin"]], "P", "L"
        )["net"],
        "origins": sorted({t for _, t, _ in moves}),
        "by_year": {
            year: sum(
                int(hit(c, "P")) - int(hit(c, "L"))
                for _, t, c in moves
                if t[:4] == year
            )
            for year in sorted({t[:4] for _, t, _ in moves})
        },
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {"all": summary(seq), "recent": summary(seq[-70:]), "stress": stress(seq)}
    for tag in ("all", "recent"):
        for a in "NL":
            if z[tag]["scores"][a] != prior[tag]["scores"][a]:
                raise ValueError("benchmark drift")
    return z


def passes(z, main):
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        if any(
            f["P"]["hits"] <= f[a]["hits"]
            or f["P"]["mae_pp"] > f[a]["mae_pp"]
            or f["P"]["directional_n"] < f[a]["directional_n"]
            for a in "NL"
        ):
            return False
    if not main:
        return True
    stats = z["all"]
    return stats["moves"]["P"]["net"] > max(
        stats["equal_expected_net"], *(stats["moves"][a]["net"] for a in ARMS[1:])
    ) and all(
        z["stress"][k] > 0
        for k in ("spaced", "two_months", "without_bj", "without_last_five")
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    tree = json.loads(_verified(OUTPUT_ROOT / TREES, doc["inputs"][TREES]))
    results: dict[str, dict] = {}
    for stage, g in tree["publication_proxy"].items():
        pools = {
            k: set(g["groups"][k]).intersection(cal[min(cal)][1])
            for k in ("donors", "market16")
        }
        if pools["donors"] & pools["market16"] or min(map(len, pools.values())) < 2:
            raise ValueError("invalid donor populations")
        tape = replay(g["windows"], cal, {"initial": 2, "revision": 1}[stage], pools)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "pools": {k: sorted(v) for k, v in pools.items()},
            "results": {},
            "checks": {},
        }
        for k in ("primary", "joint", "external", "market16"):
            z = report(
                tape if k == "primary" else tape[19:], g["groups"][k], g["results"][k]
            )
            out["results"][k] = z
            out["checks"][k] = passes(z, k == "joint")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_giveback"
    )
    final.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return final


if __name__ == "__main__":
    run(build)
