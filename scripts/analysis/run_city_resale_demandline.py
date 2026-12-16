"""Paired six-month reversal scoring, separate from the next-release diagnostic."""

from datetime import date
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_demandline import ARMS, load, replay
from .city_reversal_metrics import paired
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-slicespan-20261215-v1.json"
PARENT_SHA = "f00d73a9e044acd407a1cb7b0516b74426ccdb28bc4e9bf978fdb4f49026b2c1"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEMANDLINE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "0416d4b1f7b4a79102faa001c78ee439009b32de0b353c736722bb6c1c1e51b2"


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cs),
        "months": len(seq),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
    }


def local(seq, k, cal):
    cs = [w["cities"][k] for w in seq]
    expected = 0.0
    by_side = {}
    for s, tag in ((-1, "cold"), (1, "hot")):
        pool = [c for c in cs if changed(c, "X") and c["forecast_sign"]["X"] == s]
        eligible = [c for c in cs if c["volume"]["s"] == s]
        entry: dict = {"n": len(eligible), "pool": len(pool)}
        by_side[tag] = entry
        for a in "VP":
            entry[a] = paired([c for c in eligible if changed(c, a)], a, "L")
        if pool:
            expected += entry["P"]["n"] * mean(s * c["observed_sign"] for c in pool)
        if cal is not None:
            pairs = []
            for w in seq:
                if w["cities"][k]["volume"]["s"] != s:
                    continue
                m = date.fromisoformat(w["reference_month"] + "-01")
                future = add_months(m, 1)
                if str(cal[future][0]) <= w["origin"]:
                    raise ValueError("not a future release")
                pairs.append(
                    tuple(
                        (cal[d][1][k] > 1000) - (cal[d][1][k] < 1000)
                        for d in (m, future)
                    )
                )
            entry["next_release"] = {
                "line": sum(y == s for x, y in pairs),
                "hold": sum(y == x for x, y in pairs),
            }
    return {
        "ready": sum(c["volume"]["ready"] for c in cs),
        "expected": expected,
        "sides": by_side,
    }


def report(tape, members, prior=None):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {"all": summary(seq), "recent": summary(seq[-70:]), "stress": stress(seq)}
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        if (prior and any(f[a] != prior[tag]["scores"][a] for a in "NL")) or any(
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
    net = moves["P"]["net"]
    st = z["stress"]
    return (
        net > max(z["local"]["expected"], *(moves[a]["net"] for a in "VXD"))
        and min(st["without_year"], st["spaced"], st["two_months"]) > 0
        and all(part["moves"]["P"]["net"] > 0 for part in z.get("periods", {}).values())
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual windows")
    cal, _ = sources(doc, books)
    data, lines, stamp = load(doc)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g["windows"], cal, data, lines, {"initial": 2, "revision": 1}[s])
        if max(w["issued_on"] for w in tape) >= stamp[:10]:
            raise ValueError("review acquisition boundary")
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in ("primary", "joint"):
                out["checks"][k] = gate(z, False)
        for k, seq in (("北京", tape), ("深圳", tape[19:])):
            z = report(seq, [k])
            z["local"] = local(seq, k, cal if s == "initial" else None)
            z["stress"]["without_year"] = z["all"]["moves"]["P"]["net"] - max(
                [0, *z["stress"]["by_year"].values()]
            )
            if k == "北京":
                z["periods"] = {
                    name: summary(
                        [
                            {**w, "cities": {k: w["cities"][k]}}
                            for w in seq
                            if (w["origin"] < "2020-11") == early
                        ]
                    )
                    for name, early in (("early", True), ("late", False))
                }
            out["results"][k] = z
            out["checks"][k] = passes(z)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_demandline"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, demandline_available_at=stamp)
    return final


if __name__ == "__main__":
    run(build)
