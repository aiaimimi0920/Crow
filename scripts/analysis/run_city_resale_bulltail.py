"""How many missed rises could an expiring bullish signal recover?"""

from collections import Counter
from math import fsum

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_bulltail import ARMS, replay
from .city_resale_misscover import cover
from .city_reversal_metrics import paired
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-slottrade-20261215-v1.json"
PARENT_SHA = "f25fb06e448e1165114ac6374464a6f10419d0db2eef918c7ce0cff38f42b4fe"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BULLTAIL_PROTOCOL_20261215.md"
PROTOCOL_SHA = "67cc54e4515f6f1fddbdbe7af9f7d0a823d75664d4f28ad79cd01856d579d8bf"


def potential(seq):
    gains: dict[str, Counter] = {
        key: Counter() for key in ("empty", "once", "A", "X", "R", "P", "D")
    }
    missed: Counter[str] = Counter()
    for w in seq:
        for k, c in w["cities"].items():
            if not (
                c["empty"] and c["forecast_sign"]["L"] < 0 and c["observed_sign"] > 0
            ):
                continue
            missed[k] += 1
            gains["empty"][w["origin"]] += 1
            if c["old"]:
                gains["once"][w["origin"]] += 1
            for key in "AXRPD":
                if changed(c, key):
                    gains[key][w["origin"]] += 1
    return {
        "by_city": dict(missed),
        "bounds": {k: cover(v) for k, v in gains.items()},
        "months": sum(all(c["empty"] for c in w["cities"].values()) for w in seq),
    }


def grid(cs):
    def effect(rows, a):
        return [
            len(rows),
            sum(c["observed_sign"] for c in rows),
            fsum(
                abs(c["forecast_pct"][a] - c["observed_pct"])
                - abs(c["forecast_pct"]["L"] - c["observed_pct"])
                for c in rows
            ),
        ]

    return {
        a + str(j): effect([c for c in cs if changed(c, a) and c["old"]["age"] <= j], a)
        for a in "AXRP"
        for j in range(1, 6)
    }


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cs),
        "months": len(seq),
        "potential": potential(seq),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
        "grid": grid(cs),
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "last32": summary(seq[-32:]),
        "stress": stress(seq),
    }
    for tag in ("all", "recent", "last32"):
        if any(z[tag]["scores"][a] != prior[tag]["scores"][a] for a in "NL"):
            raise ValueError("benchmark drift")
    ends: Counter[str] = Counter()
    before = others = 0
    for w in seq:
        for k, c in w["cities"].items():
            if changed(c, "P"):
                v = c["observed_sign"]
                ends[c["old"]["end"]] += v
                if k not in ("北京", "深圳"):
                    others += v
                if w["origin"] < "2026":
                    before += v
    z["stress"].update(
        by_end=dict(ends),
        without_end=ends.total() - max([0, *ends.values()]),
        without_2026=before,
        without_pair=others,
    )
    return z


def passes(z, main):
    v = z["all"]["moves"]
    return gate(z, False) and (
        not main
        or (
            all(v["P"]["net"] > v[a]["net"] for a in "AXRD")
            and all(
                z["stress"][k] > 0
                for k in (
                    "without_end",
                    "spaced",
                    "two_months",
                    "without_2026",
                    "without_pair",
                )
            )
        )
    )


def simultaneous(results):
    groups = [
        g["results"][k]
        for g in results.values()
        for k in ("primary", "joint", "other48", "market16")
    ]
    return [
        key
        for key in groups[0]["all"]["grid"]
        if all(
            z["all"]["grid"][key][1] > 0 and z["all"]["grid"][key][2] <= 0
            for z in groups
        )
    ]


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("unexpected actual windows")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g["windows"], g["groups"], cal, {"initial": 2, "revision": 1}[s])
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in ("primary", "joint", "other48", "market16"):
                out["checks"][k] = passes(z, k != "primary")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bulltail"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False, simultaneous_grid=simultaneous(results)
    )
    return final


if __name__ == "__main__":
    run(build)
