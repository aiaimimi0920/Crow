"""Paired direction, conditional random comparison and overlap stress for half pace."""

from collections import Counter
from math import fsum

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_halfpace import ARMS, replay
from .city_resale_misscover import cover
from .city_reversal_metrics import paired
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bulltail-20261215-v1.json"
PARENT_SHA = "b8fd36d62f6b041155715d75d71e0a1c5ab806e98e7f5079488395314de36327"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_HALFPACE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "06d71f32a6f3b6104013e3dfb59b9d2de8439401d55776c84dd0689da5d78f2b"


def side(seq, s):
    opportunities: dict[str, Counter] = {
        a: Counter() for a in ("total", "same", "A", "B", "P")
    }
    random = []
    moves = []
    for w in seq:
        cells = [c for c in w["cities"].values() if c["forecast_sign"]["L"] == s]
        eligible = [c for c in cells if c["same"]]
        selected = [c for c in eligible if changed(c, "P")]
        if selected:
            moves.extend(selected)
            random.append(
                len(selected)
                * sum(-s * c["observed_sign"] for c in eligible)
                / len(eligible)
            )
        for c in cells:
            if c["observed_sign"] != -s:
                continue
            for key, bag in opportunities.items():
                if key == "total" or (c["same"] if key == "same" else changed(c, key)):
                    bag[w["origin"]] += 1
    return {
        "moves": paired(moves, "P", "L"),
        "random_net": fsum(random),
        "bounds": {a: cover(v) for a, v in opportunities.items()},
    }


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cs),
        "months": len(seq),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
        "bull": side(seq, 1),
        "bear": side(seq, -1),
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {"all": summary(seq), "recent": summary(seq[-70:]), "stress": stress(seq)}
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        if (
            any(f[a] != prior[tag]["scores"][a] for a in "NL")
            or f["P"]["directional_n"] != f["L"]["directional_n"]
        ):
            raise ValueError("baseline or coverage drift")
    st = z["stress"]
    net = z["all"]["moves"]["P"]["net"]
    st.update(
        without_year=net - max([0, *st["by_year"].values()]),
        without_pair=sum(
            -c["forecast_sign"]["L"] * c["observed_sign"]
            for w in seq
            for k, c in w["cities"].items()
            if k not in ("北京", "深圳") and changed(c, "P")
        ),
    )
    return z


def passes(z, main):
    f = z["all"]
    v = f["moves"]
    return gate(z, False) and (
        not main
        or (
            v["P"]["net"]
            > max(
                f["bull"]["random_net"] + f["bear"]["random_net"],
                *(v[a]["net"] for a in "ABCX"),
            )
            and all(
                z["stress"][key] > 0
                for key in ("without_year", "without_pair", "spaced", "two_months")
            )
        )
    )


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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_halfpace"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final["independent_city_verified"] = False
    return final


if __name__ == "__main__":
    run(build)
