"""Test temporal replication without using eventual overlap as a trading rule."""

from collections import Counter

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_slicespan import ARMS, replay
from .city_reversal_metrics import paired
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_loanslice import load
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-loanslice-20261215-v1.json"
PARENT_SHA = "87966bf5ce4502536ce3e35ab15dd68da5b6d2a6207657030ee70db292c4ab2a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SLICESPAN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "117313e0fbe7dc9a9b07be3ac4569ccc29b75bf0a091b504470a962da7cc2132"


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    by_report: dict[str, Counter] = {a: Counter() for a in ARMS}
    for w in seq:
        for c in w["cities"].values():
            for a in ARMS:
                if changed(c, a):
                    by_report[a][w["evidence"]["month"]] += (
                        c["observed_sign"] * c["forecast_sign"][a]
                    )
    return {
        "n": len(cs),
        "months": len(seq),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
        "reports": {a: dict(v) for a, v in by_report.items()},
    }


def distinct(seq):
    conflicts = [
        i
        for i, w in enumerate(seq)
        if w["evidence"]["spans"]["Q"]["state"] == "conflict"
    ]
    return [
        c
        for i, w in enumerate(seq)
        if all(abs(i - j) >= 6 for j in conflicts)
        for c in w["cities"].values()
        if changed(c, "P")
    ]


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {"all": summary(seq), "recent": summary(seq[-70:]), "stress": stress(seq)}
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        if (
            any(f[a] != prior[tag]["scores"][a] for a in "NL")
            or f["Q"] != prior[tag]["scores"]["P"]
            or any(f[a]["directional_n"] != f["L"]["directional_n"] for a in ARMS)
        ):
            raise ValueError("different scores or coverage")
    st = z["stress"]
    releases = z["all"]["reports"]["P"]
    net = sum(releases.values())
    first: dict[tuple[str, str], int] = {}
    for w in seq:
        for k, c in w["cities"].items():
            if changed(c, "P"):
                first.setdefault(
                    (k, w["evidence"]["month"]),
                    c["observed_sign"] * c["forecast_sign"]["P"],
                )
    st.update(
        without_report=net - max([0, *releases.values()]),
        without_year=net - max([0, *st["by_year"].values()]),
        first_report=sum(first.values()),
        other_years=sum(
            v for k, v in releases.items() if k[:4] not in ("2014", "2019")
        ),
        distinct=paired(distinct(seq), "P", "L"),
    )
    return z


def passes(z, main):
    v = z["all"]["moves"]
    return gate(z, False) and (
        not main
        or (
            all(v["P"]["net"] > v[a]["net"] for a in "MQYH")
            and z["stress"]["distinct"]["net"] > 0
            and all(
                z["stress"][k] > 0
                for k in (
                    "without_report",
                    "without_year",
                    "spaced",
                    "two_months",
                    "first_report",
                    "other_years",
                )
            )
        )
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual windows")
    cal, _ = sources(doc, books)
    panels, stamp = load(doc)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g["windows"], cal, panels, {"initial": 2, "revision": 1}[s])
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
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_slicespan"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, loanslice_available_at=stamp)
    return final


if __name__ == "__main__":
    run(build)
