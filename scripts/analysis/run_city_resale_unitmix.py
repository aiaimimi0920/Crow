"""Paired replay of a unit-size veto in two distinct housing markets."""

from collections import Counter
from datetime import datetime

import numpy as np

from .city_direction_metrics import error, hit, scores
from .city_fold_harness import run
from .city_paired_study import intervals
from .city_resale_unitmix import ARMS, gz_rows, replay, wh_rows
from .city_reversal_metrics import paired
from .run_city_resale_bloctest import passes, pressure
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-arearank-20261215-v1.json"
PARENT_SHA = "9500fb63bf0158f4754d568919c9a628c9d300881b5442946a0171be9a785484"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_UNITMIX_PROTOCOL_20261215.md"
PROTOCOL_SHA = "9b9c7489748392c099f99cda62bb4c702c92c51160a3da52b2c38e3a325eb056"
STAMP = "2026-12-15T12:16:07.213230+08:00"


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NLJ" + ARMS},
        "pairs": {a + "-" + b: paired(rows, a, b) for a in ARMS for b in "NLJ"},
        "added": {
            a: paired(
                [c for c in rows if c["forecast_sign"][a] != c["forecast_sign"]["J"]],
                a,
                "J",
            )
            for a in ARMS
        },
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    days = tuple(w["origin"] for w in seq)
    monthly = {
        a: np.array(
            [[(hit(c, a), error(c, a)) for c in w["cities"].values()] for w in seq]
        ).sum(axis=1)
        for a in "NLJP"
    }
    deltas = {"P-" + b: monthly["P"] - monthly[b] for b in "NLJ"}
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "pressure": {"P-" + b: pressure(seq, "P", b) for b in "NLJ"},
        "intervals": intervals(days, deltas, len(seq) * len(members)),
    }
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][k] != prior[tag]["scores"][k] for k in "NLJ"):
            raise ValueError("different anchors")
    return z


def audit(tape, k):
    states = Counter(w["units"][k]["state"] for w in tape)
    ok = [w for w in tape if w["units"][k]["state"] == "ok"]
    rows = [w["cities"][k] for w in ok]

    def opposite(c):
        return c["forecast_sign"]["J"] * c["observed_sign"] < 0

    return {
        "states": dict(states),
        "ahead": sum(w["units"][k]["month"] > w["reference_month"] for w in ok),
        "opportunities": sum(opposite(c) for c in rows),
        "conflicting": sum(w["units"][k]["R"] * w["units"][k]["W"] < 0 for w in ok),
        "added": {
            a: paired(
                [c for c in rows if c["forecast_sign"][a] != c["forecast_sign"]["J"]],
                a,
                "J",
            )
            for a in ARMS
        },
        "decisions": [
            {
                "origin": w["origin"],
                "month": w["units"][k]["month"],
                "hit": hit(w["cities"][k], "V"),
                "arms": "".join(
                    a
                    for a in ARMS
                    if w["cities"][k]["forecast_sign"][a]
                    != w["cities"][k]["forecast_sign"]["J"]
                ),
            }
            for w in ok
            if w["cities"][k]["forecast_sign"]["V"]
            != w["cities"][k]["forecast_sign"]["J"]
        ],
    }


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    records = {"广州": gz_rows(doc), "武汉": wh_rows(doc)}
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], records)
        if (
            max(w["issued_on"] for w in tape) >= STAMP[:10]
            or datetime.fromisoformat(STAMP) > datetime.now().astimezone()
        ):
            raise ValueError("review actual clock")
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "local": {k: audit(tape, k) for k in records},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_unitmix"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, unitmix_available_at=STAMP)
    return final


if __name__ == "__main__":
    run(build)
