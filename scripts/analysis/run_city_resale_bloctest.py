"""Paired unaltered-denominator and concentration audit of donor splits."""

import json
from collections import Counter
from datetime import date

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT
from src.analysis.six_month.contracts import add_months

from .city_direction_metrics import error, hit, scores
from .city_fold_harness import run
from .city_paired_study import intervals
from .city_resale_bloctest import distribution, replay
from .city_resale_shockproof import sensitivity
from .city_resale_signbound import label
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_earlybloc import PARENT as MASS
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_votemass import TWIN

PARENT = "city-resale-blocdrift-20261215-v1.json"
PARENT_SHA = "493cd3e66b993b8aa0f726a0698974dfcf146c59911618ea538ffaecaf2394a0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BLOCTEST_PROTOCOL_20261215.md"
PROTOCOL_SHA = "69837bce0ff0ca5a577c2a4922c2df2d5e79ef71bf620ce9d1a6401b107bc7a7"
PAIRS = {a + "-" + b: (a, b) for a in "BP" for b in "NLJ"}


def pressure(seq, a, b):
    years: Counter[str] = Counter()
    next_month: dict[str, int] = {}
    spaced = 0
    for i, w in enumerate(seq):
        for k, c in w["cities"].items():
            if c["forecast_sign"][a] == c["forecast_sign"][b]:
                continue
            gain = int(hit(c, a)) - int(hit(c, b))
            years[w["origin"][:4]] += gain
            if i >= next_month.get(k, 0):
                next_month[k] = i + 6
                spaced += gain
    return {
        **sensitivity(seq, a + "-" + b),
        "by_year": dict(years),
        "drop_two_years": sum(sorted([0, 0, *years.values()])[:-2]),
        "spaced": spaced,
    }


def adverse(seq, a, cal):
    robust = 0
    for w in seq:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k, c in w["cities"].items():
            s = c["forecast_sign"]
            if s[a] == s["L"]:
                continue
            if s[a] != -1 or s["L"] != 1:
                raise ValueError("unexpected switch")
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            robust += int(label(ticks, 63) < 0)
    return robust


def summary(seq, masks, cal):
    rows = [c for w in seq for c in w["cities"].values()]
    pairs = {p: paired(rows, a, b) for p, (a, b) in PAIRS.items()}
    draws = distribution(seq, masks)
    for k in ("net", "mae_delta_pp"):
        if abs(draws[k]["original"] - pairs["B-J"][k]) > 1e-10:
            raise ValueError("unexpected random baseline")
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NLJBP"},
        "pairs": pairs,
        "draws_vs_J": draws,
        "robust_vs_L": {a: adverse(seq, a, cal) for a in "BP"},
    }


def report(tape, members, prior, masks, cal):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    days = tuple(w["origin"] for w in seq)
    monthly = {
        a: np.array(
            [[(hit(c, a), error(c, a)) for c in w["cities"].values()] for w in seq]
        ).sum(axis=1)
        for a in "NLJBP"
    }
    deltas = {p: monthly[a] - monthly[b] for p, (a, b) in PAIRS.items()}
    z = {
        "all": summary(seq, masks, cal),
        "recent": summary(seq[-70:], masks, cal),
        "pressure": {p: pressure(seq, a, b) for p, (a, b) in PAIRS.items()},
        "intervals": intervals(days, deltas, len(seq) * len(members)),
    }
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][k] != prior[tag]["scores"][k] for k in "NLJB"):
            raise ValueError("different anchors")
    return z


def passes(z, arm):
    for ref in "NLJ":
        p = arm + "-" + ref
        for tag in ("all", "recent"):
            res = z[tag]
            if (
                res["pairs"][p]["net"] < int(tag == "all")
                or res["pairs"][p]["mae_delta_pp"] > 0
                or res["scores"][arm]["directional_n"]
                < res["scores"][ref]["directional_n"]
            ):
                return False
        h = z["pressure"][p]
        if (
            min(
                h["spaced"],
                h["drop_two_years"],
                h["two_months"][0],
                h["also_one_city"][0],
                *(z["intervals"][n][p]["hit_delta_pp"][0] for n in (12, 24)),
            )
            <= 0
        ):
            return False
    return True


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    mass, twin = [
        json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
            "publication_proxy"
        ]
        for name in (MASS, TWIN)
    ]
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape, masks = replay(g, mass[s], twin[s], cal, {"initial": 2, "revision": 1}[s])
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "original_checks": {},
        }
        for k, members in g["groups"].items():
            z = report(
                tape if k == "primary" else tape[19:],
                members,
                g["results"][k],
                masks,
                cal,
            )
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
                out["original_checks"][k] = passes(z, "B")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bloctest"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        original_passed=all(
            all(v["original_checks"].values()) for v in results.values()
        ),
    )
    return final


if __name__ == "__main__":
    run(build)
