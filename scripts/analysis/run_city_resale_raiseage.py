"""Test one-month confirmation against the unchanged city-level calls."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_raiseage import (
    ARMS,
    benchmark,
    by_age,
    delta,
    feasible,
    replay,
    sweep,
    upgrades,
)
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_bandyear import BASE
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-deedask-20261215-v1.json"
PARENT_SHA = "61d563fc8e51cce37f243d9616d823429adbda5e9a60e7b6602d1f7e17b9c8a8"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RAISEAGE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "01f61db4d1abe63f7c6669374edfa590f66cd22a22a9e474964624c0be6cdaec"
REQUIRED = ("primary", "joint", "outside51", "outside47", "market16")


def summary(seq, longest):
    rows = [c for w in seq for c in w["cities"].values()]
    events = upgrades(seq)
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in rows if changed(c, a)], a, "L") for a in ARMS},
        "by_age": by_age(events),
        "uniform_net": benchmark(events),
        "curve": sweep(events, len(rows), longest),
        "left_censored": sum(c["side"] == 1 and c["age"] is None for c in rows),
    }


def report(tape, members, prior, longest):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {
        "all": summary(seq, longest),
        "recent": summary(seq[-70:], longest),
        "stress": stress(seq),
    }
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        if prior and any(f[a] != prior[tag]["scores"][a] for a in "NL"):
            raise ValueError("different baseline")
        if any(f[a]["directional_n"] != f["L"]["directional_n"] for a in ARMS):
            raise ValueError("different coverage")
    # P can change only the first origin of any one continuous run.
    gains = [delta(c) for _, _, c in upgrades(seq) if c["age"] == 1]
    z["stress"]["without_run"] = sum(gains) - max([0, *gains])
    z["possible_waits"] = sorted(
        feasible([z[tag]["curve"] for tag in ("all", "recent")])
    )
    return z


def passes(z):
    return (
        gate(z, False)
        and z["all"]["moves"]["P"]["net"] > z["all"]["uniform_net"]
        and min(z["stress"][k] for k in ("spaced", "two_months", "without_run")) > 0
    )


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    base = json.loads(_verified(OUTPUT_ROOT / BASE, doc["inputs"][BASE]))[
        "publication_proxy"
    ]
    tapes = {}
    for s, g in doc["publication_proxy"].items():
        old = base[s]["results"]
        tapes[s] = replay(
            g["windows"],
            {"initial": 2, "revision": 1}[s],
            old["joint"]["ledger"] + old["market16"]["ledger"],
        )
    longest = max(c["age"] for tape in tapes.values() for _, _, c in upgrades(tape))
    common = set(range(longest + 1))
    results: dict[str, dict] = {}
    for s, tape in tapes.items():
        g = doc["publication_proxy"][s]
        groups = dict(g["groups"])
        for src, k, n in (("joint", "outside51", 51), ("other48", "outside47", 47)):
            groups[k] = [city for city in groups[src] if city != "深圳"]
            if len(groups[k]) != n:
                raise ValueError("unexpected discovery boundary")
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "discovery_controls": {k: groups[k] for k in ("outside51", "outside47")},
            "results": {},
            "checks": {},
        }
        for k, members in {**groups, "深圳": ["深圳"]}.items():
            z = report(
                tape if k == "primary" else tape[19:],
                members,
                g["results"].get(k),
                longest,
            )
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z)
                common.intersection_update(z["possible_waits"])
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_raiseage"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, common_waits=sorted(common))
    return final


if __name__ == "__main__":
    run(build)
