"""Distinguish a seller-led recovery from volume growth amid cuts in asking prices."""

from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_askturn import ARMS, CITIES, load, replay
from .city_reversal_metrics import paired
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-linelearn-20261215-v1.json"
PARENT_SHA = "7eb9cea5ccb663e06bca8e3d6993ed6dd5af3bb23478b6342158a64a6402956f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ASKTURN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "5183c16ecff7bcf2d4ec8048dd76a394deb0dc3e85501be32707265c2e38f7a9"


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cs),
        "months": len(seq),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {"all": summary(seq), "recent": summary(seq[-70:]), "stress": stress(seq)}
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        if any(f[a] != prior[tag]["scores"][a] for a in "NL") or any(
            f[a]["directional_n"] != f["L"]["directional_n"] for a in ARMS
        ):
            raise ValueError("different scores or coverage")
    return z


def evaluate(seq, k, cal):
    # This branch runs only after every forecast in this edition has been fixed.
    events = []
    for w in seq:
        c = w["cities"][k]
        info = c["evidence"]
        if not info["weekly"] and not info["ids"]:
            continue
        t = date.fromisoformat(w["origin"]).replace(day=1)
        m = date.fromisoformat(w["reference_month"] + "-01")
        middle = prod(cal[add_months(t, j)][1][k] for j in (2, 3, 4))
        events.append(
            {
                "origin": w["origin"],
                "info": info,
                "hold": direction(cal[m][1][k] - 1000),
                "L": c["forecast_sign"]["L"],
                "middle": direction((middle - 10**9) / 10**7),
                "target": c["observed_sign"],
            }
        )

    def results(key, v):
        sample = [
            e
            for e in events
            if e["info"][key]["q"] and (v is None or e["info"][key]["v"] == v)
        ]
        return {
            "n": len(sample),
            "up_quotes": sum(e["info"][key]["q"] > 0 for e in sample),
            **{
                y: {
                    a: sum(
                        (e["info"][key]["q"] if a == "Q" else e[a]) == e[y]
                        for e in sample
                    )
                    for a in ("Q", "hold", "L")
                }
                for y in ("middle", "target")
            },
        }

    return {
        "ledger": events,
        "comparison": {
            k0: {
                tag: results(k0, v)
                for tag, v in (
                    ("all", None),
                    ("rising", 1),
                    ("falling", -1),
                    ("no_pair", 0),
                )
            }
            for k0 in ("both", "news", "catalog")
        },
    }


def passes(z, city):
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        if (
            f["P"]["hits"] < f["L"]["hits"] + int(tag == "all")
            or f["P"]["mae_pp"] > f["L"]["mae_pp"]
        ):
            return False
    moves = z["all"]["moves"]
    return (
        moves["P"]["net"] > max(moves[a]["net"] for a in "VD")
        and min(z["stress"][k] for k in ("spaced", "two_months")) > 0
        and (city != "北京" or min(moves[a]["net"] for a in "JC") > 0)
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual windows")
    cal, _ = sources(doc, books)
    reports, weeks, stamp = load(doc)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(
            g["windows"], cal, reports, weeks, {"initial": 2, "revision": 1}[s]
        )
        if (
            max(w["issued_on"] for w in tape) >= stamp[:10]
            or sum(bool(w["cities"]["北京"]["evidence"]["weekly"]) for w in tape) != 18
        ):
            raise ValueError("review clocks or weekly sample")
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in {**g["groups"], "北京": ["北京"], "深圳": ["深圳"]}.items():
            seq = tape if k in ("primary", "北京") else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            if k in ("primary", "joint"):
                out["checks"][k] = gate(z, False)
            elif k in CITIES:
                z.update(evaluate(seq, k, cal))
                out["checks"][k] = passes(z, k)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_askturn"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, askturn_available_at=stamp)
    return final


if __name__ == "__main__":
    run(build)
