"""Paired payment stress, report-level exposure and population sensitivity."""

import json
from collections import Counter
from hashlib import sha256
from math import fsum

from src.analysis.six_month.__main__ import ROOT

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_paystress import ARMS, EXCLUDE, replay
from .city_resale_paystress_source import TABLE, join, rates
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, equal_slots, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-giveback-20261215-v1.json"
PARENT_SHA = "db198036756572eca853b18b3fb0a63bd9e416ff4ea12657496939eaa45f0092"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PAYSTRESS_PROTOCOL_20261215.md"
PROTOCOL_SHA = "65b0f30dbda3ef636448d809df4ce03a920d10da17160e39c4617380c2ce20cb"
TABLE_SHA = "06e35bf7c0851e44f0caffaa3fc6fd6c3675ad96d51fb54437cdd8e1e4c89491"


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cs),
        "months": len(seq),
        "usable": sum(bool(w["report"]) for w in seq),
        "eligible": sum(c["eligible"] for c in cs),
        "still_up": sum(c["still_up"] for c in cs),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
        "equal_expected_net": fsum(map(equal_slots, seq)),
    }


def exposure(seq):
    ledger: dict[str, Counter] = {}
    affected: Counter[str] = Counter()
    phase: Counter[str] = Counter()
    separate: dict[str, Counter] = {"urban": Counter(), "national": Counter()}
    clean = 0
    for w in seq:
        r = w["report"]
        if not r:
            continue
        q = r["quarter"]
        row = ledger.setdefault(q, Counter())
        row["months"] += 1
        for c in w["cities"].values():
            if c["eligible"]:
                row["eligible"] += 1
                row["missed"] += int(c["observed_sign"] < 0)
            gain = -c["observed_sign"]
            for scope, v in c["separate"].items():
                if v:
                    separate[scope]["changes"] += 1
                    separate[scope]["net"] += gain
            if changed(c, "P"):
                row["moves"] += 1
                row["net"] += gain
                phase[r["scope"]] += gain
                affected[q] += gain
                affected[r["previous"]] += gain
                if q not in EXCLUDE:
                    clean += gain
    return {
        "ledger": ledger,
        "affected": affected,
        "phases": phase,
        "independent_scopes": separate,
        "without_special_text": clean,
        "without_report": sum(phase.values()) - max([0, *affected.values()]),
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "stress": stress(seq),
        "release": exposure(seq),
    }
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
    moves = stats["moves"]
    if moves["P"]["net"] <= max(
        stats["equal_expected_net"], *(moves[a]["net"] for a in ARMS[1:])
    ):
        return False
    r = z["release"]
    return min(
        r["without_special_text"],
        r["without_report"],
        r["phases"]["urban"],
        r["phases"]["national"],
    ) > 0 and all(
        z["stress"][k] > 0
        for k in ("spaced", "two_months", "without_bj", "without_last_five")
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"].update(
        {PROTOCOL: PROTOCOL_SHA, TABLE.relative_to(ROOT).as_posix(): TABLE_SHA}
    )
    path = "scripts/analysis/city_resale_paystress_source.py"
    doc["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    series = join(json.loads(_verified(TABLE, TABLE_SHA)), rates())
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    first = min(v["retrieved"] for v in series.values())
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g["windows"], cal, {"initial": 2, "revision": 1}[stage], series)
        if max(w["issued_on"] for w in tape) >= first[:10]:
            raise ValueError("actual clock overlap")
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, prior in g["results"].items():
            z = report(tape if k == "primary" else tape[19:], g["groups"][k], prior)
            out["results"][k] = z
            out["checks"][k] = passes(z, k == "joint")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_paystress"
    )
    final.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        first_report_retrieved=first,
    )
    return final


if __name__ == "__main__":
    run(build)
