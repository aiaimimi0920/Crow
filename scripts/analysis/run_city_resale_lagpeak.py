"""Assess timing separately from selection inside a shrinking majority."""

from math import fsum

import numpy as np

from .city_direction_metrics import error, hit, scores
from .city_fold_harness import run
from .city_paired_study import intervals
from .city_resale_lagpeak import ARMS, replay
from .city_resale_shockproof import floor_after_shocks
from .city_reversal_metrics import paired
from .run_city_resale_bloctest import passes, pressure
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bloctest-20261215-v1.json"
PARENT_SHA = "0cefbeda8cb9bd3ccb83ff88a149e23f1be0d43685433bbf423a5a349b4761ff"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LAGPEAK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "46c61ea8ce4236de446992cffab0a1b97d7902bf17e8d8017ec9fb7ae89eced8"


def moved(c, a):
    return c["forecast_sign"][a] != c["forecast_sign"]["J"]


def opportunity(seq):
    monthly = []
    for w in seq:
        pool = [c for c in w["cities"].values() if moved(c, "D")]
        miss = sum(c["observed_sign"] < 0 for c in pool)
        benefit = -sum(c["observed_sign"] for c in pool)
        z = {"origin": w["origin"], "pool": len(pool), "ceiling": miss}
        for a in "PW":
            batch = [c for c in pool if moved(c, a)]
            if len(batch) != sum(moved(c, a) for c in w["cities"].values()):
                raise ValueError("action outside opportunity set")
            z[a] = {
                **paired(batch, a, "J"),
                "expected": len(batch) * benefit / len(pool) if pool else 0.0,
            }
        monthly.append(z)

    def part(rows):
        return {
            "pool": sum(u["pool"] for u in rows),
            "ceiling": sum(u["ceiling"] for u in rows),
            **{
                a: {
                    k: fsum(u[a][k] for u in rows)
                    for k in ("n", "gained", "lost", "net", "expected")
                }
                for a in "PW"
            },
        }

    return {
        "all": part(monthly),
        "2019": part([u for u in monthly if u["origin"].startswith("2019")]),
        "other": part([u for u in monthly if not u["origin"].startswith("2019")]),
        "ceiling_two_months": int(
            floor_after_shocks(np.array([[u["ceiling"]] for u in monthly]))[0]
        ),
        "months": [u for u in monthly if u["pool"]],
    }


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NLJ" + ARMS},
        "pairs": {a + "-" + b: paired(rows, a, b) for a in ARMS for b in "NLJ"},
        "added": {a: paired([c for c in rows if moved(c, a)], a, "J") for a in ARMS},
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    days = tuple(w["origin"] for w in seq)
    monthly = {
        a: np.array(
            [[(hit(c, a), error(c, a)) for c in w["cities"].values()] for w in seq]
        ).sum(axis=1)
        for a in "NLJPW"
    }
    pairs = {a + "-" + b: (a, b) for a in "PW" for b in "NLJ"}
    deltas = {p: monthly[a] - monthly[b] for p, (a, b) in pairs.items()}
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "opportunity": opportunity(seq),
        "pressure": {p: pressure(seq, a, b) for p, (a, b) in pairs.items()},
        "intervals": intervals(days, deltas, len(seq) * len(members)),
    }
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][k] != prior[tag]["scores"][k] for k in "NLJ"):
            raise ValueError("different anchors")
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[s])
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "quarter_checks": {},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
                out["quarter_checks"][k] = passes(z, "W")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_lagpeak"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        quarter_passed=all(all(v["quarter_checks"].values()) for v in results.values()),
    )
    return final


if __name__ == "__main__":
    run(build)
