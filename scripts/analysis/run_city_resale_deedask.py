"""Monthly transfer versus contract volume, paired with listed prices."""

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_deedask import ARMS, CITY, DIGEST, MANIFEST, load, replay, signals
from .city_reversal_metrics import paired
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-askturn-20261215-v1.json"
PARENT_SHA = "362a99eec136ffd938270e1cb9b4d4c1be95d4422dd9d679c3b96f1d9903a5c6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEEDASK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "53ebedadb87e577df7240cb63d9bcfbb09bbd84f0e874b0ec1d70345af5281c9"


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


def ledger(seq):
    out = []
    for w in seq:
        proof = w["evidence"]
        if not proof["issued"]:
            continue
        a, c, v = signals(proof["now"])
        row = w["cities"][CITY]
        s = row["forecast_sign"]
        out.append(
            {
                "origin": w["origin"],
                "ask": a,
                "contracts": c,
                "units": v,
                "N": s["N"],
                "L": s["L"],
                "actual": row["observed_sign"],
                "actions": "".join(arm for arm in ARMS if changed(row, arm)),
            }
        )
    return out


def passes(z):
    moves = z["all"]["moves"]
    return (
        gate(z, False)
        and moves["P"]["net"] > max(moves[a]["net"] for a in "VBC")
        and min(z["stress"][k] for k in ("spaced", "two_months")) > 0
    )


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, MANIFEST: DIGEST})
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual windows")
    data = load()
    stamp = max(r["acquired"] for r in data.values())
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g["windows"], data)
        if max(w["issued_on"] for w in tape) >= min(
            r["acquired"][:10] for r in data.values()
        ):
            raise ValueError("review retrieval clock")
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in {**g["groups"], CITY: [CITY]}.items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            if k in ("primary", "joint"):
                out["checks"][k] = gate(z, False)
            elif k == CITY:
                z["ledger"] = ledger(seq)
                out["checks"][k] = passes(z)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_deedask"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, deedask_available_at=stamp)
    return final


if __name__ == "__main__":
    run(build)
