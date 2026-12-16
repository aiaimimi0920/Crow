"""Increment beyond the original two-model false-recovery alarm."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_earlybloc import ARMS, diff_rows, random_panel, replay
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_giveback import changed
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_votemass import KNOWN, TWIN
from .run_city_resale_votesize import passes, pressure

PARENT = "city-resale-votemass-20261215-v1.json"
PARENT_SHA = "31248fa5bedc96897f30c5e2e3138f1920fdb2bcb102cb9026c78f6a139b2a42"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_EARLYBLOC_PROTOCOL_20261215.md"
PROTOCOL_SHA = "d86ba340e24fff2f2d7d299693809ae4e3ad9c5f17c03e30404157f9c959bf03"


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    outside = [
        c for w in seq if w["origin"][:4] not in KNOWN for c in w["cities"].values()
    ]
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in rows if changed(c, a)], a, "L") for a in ARMS},
        "added": {
            a: paired(
                [c for c in rows if c["forecast_sign"][a] != c["forecast_sign"]["J"]],
                a,
                "J",
            )
            for a in ARMS
        },
        "beyond": {a: paired(outside, a, "J") for a in ARMS},
        "over_J": {a: paired(rows, a, "J") for a in ARMS},
        "random": random_panel(rows),
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "pressure": {"P": pressure(seq, "P"), "extra": pressure(diff_rows(seq), "P")},
    }
    z["stress"] = z["pressure"]["P"]
    for tag in ("all", "recent"):
        a = z[tag]
        if any(a["scores"][k] != prior[tag]["scores"][k] for k in "NLJ"):
            raise ValueError("different anchors")
        if any(
            a["moves"][k]["net"] != a["added"][k]["net"] + a["moves"]["J"]["net"]
            for k in ARMS
        ):
            raise ValueError("inconsistent attribution")
    return z


def eligible(z):
    if (
        not passes(z, "P")
        or min(
            z["pressure"]["extra"][k]
            for k in ("spaced", "two_months", "drop_two_years")
        )
        <= 0
    ):
        return False
    return all(
        z[tag]["over_J"]["P"]["net"] >= int(tag == "all")
        and z[tag]["over_J"]["P"]["mae_delta_pp"] <= 0
        for tag in ("all", "recent")
    )


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    original = json.loads(_verified(OUTPUT_ROOT / TWIN, doc["inputs"][TWIN]))[
        "publication_proxy"
    ]
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g, original[s]["windows"])
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = eligible(z)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_earlybloc"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
