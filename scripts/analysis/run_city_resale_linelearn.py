"""Keep a hindsight ceiling separate from predictions using only mature events."""

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_linelearn import ARMS, ceiling, event, replay
from .city_reversal_metrics import paired
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-demandline-20261215-v1.json"
PARENT_SHA = "2994e3e4a2f5c2d6cd113fc10b9e5fdbdc4d7a203fcfcbdf077c719cfa0e7daf"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LINELEARN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "1009be7d6d76d631f39895ad7390307dd78f1c8b8f60d9ebbb698773368f780c"


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cs),
        "months": len(seq),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "fits": {
            a: sum(bool(c["fits"].get(a, {}).get("rule")) for c in cs) for a in ARMS
        },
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


def passes(z):
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        if (
            f["P"]["hits"] < f["L"]["hits"] + int(tag == "all")
            or f["P"]["mae_pp"] > f["L"]["mae_pp"]
        ):
            return False
    moves = z["all"]["moves"]
    return (
        moves["P"]["net"] > max(moves[a]["net"] for a in "RV")
        and min(z["stress"][k] for k in ("spaced", "two_months")) > 0
    )


def hindsight(panels, k, arm):
    versions = {}
    for s, g in panels.items():
        rows = g["windows"] if k == "北京" else g["windows"][19:]
        versions[s] = [
            e
            for i, w in enumerate(rows)
            if (e := event(i, w["cities"][k], arm)) is not None
        ]
    return ceiling(versions, 175 if k == "北京" else 156)


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual windows")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g["windows"], cal)
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in {**g["groups"], "北京": ["北京"], "深圳": ["深圳"]}.items():
            z = report(
                tape if k in ("primary", "北京") else tape[19:],
                members,
                g["results"][k],
            )
            out["results"][k] = z
            if k in ("primary", "joint"):
                out["checks"][k] = gate(z, False)
            elif k in ("北京", "深圳"):
                out["checks"][k] = passes(z)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_linelearn"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        hindsight_only={
            k: {a: hindsight(doc["publication_proxy"], k, a) for a in ARMS}
            for k in ("北京", "深圳")
        },
    )
    return final


if __name__ == "__main__":
    run(build)
