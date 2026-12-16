"""Same-origin scoring, with hindsight ceilings kept separate from forecasts."""

from src.analysis.six_month.__main__ import ROOT

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_rentcpi_source import DATA, decode
from .city_resale_rentturn import ARMS, ceiling, replay
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-rentcpi-20261215-v1.json"
PARENT_SHA = "741590242ac53bb42796c7edf289cf3e7b7bf6a0f4f0730d9ee0cd976f65c993"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RENTTURN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "aaddde517fb1bfa17c35ce3400f21577951150e3e98e10541a8a2b6ac39f26d8"


def summary(seq):
    cells = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cells),
        "available": sum(w["pulse"] is not None for w in seq),
        "scores": {a: scores(cells, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cells if changed(c, a)], a, "L") for a in ARMS},
    }


def report(seq, members, prior):
    rows = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in seq]
    z = {
        "all": summary(rows),
        "recent": summary(rows[-70:]),
        "stress": stress(rows),
        "ceiling": ceiling(rows),
    }
    monthly = {}
    for w in rows:
        movers = [c for c in w["cities"].values() if changed(c, "P")]
        if movers:
            monthly[w["reference_month"]] = paired(movers, "P", "L")["net"]
    z["stress"].update(
        by_release=monthly,
        without_release=sum(monthly.values()) - max([0, *monthly.values()]),
    )
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][a] != prior[tag]["scores"][a] for a in "NL"):
            raise ValueError("different scores")
    ceiling_ = z["ceiling"]
    if (
        ceiling_["city"]["possible"] != z["all"]["moves"]["C"]["gained"]
        or any(
            z["all"]["moves"][a]["net"] > ceiling_["whole"]["possible"] for a in ARMS
        )
        or z["stress"]["two_months"] > ceiling_["whole"]["after_two"]
    ):
        raise ValueError("invalid ceiling")
    return z


def passes(z, k):
    if not gate(z, False):
        return False
    moves = z["all"]["moves"]
    return k not in ("other48", "market16") or (
        moves["P"]["net"] > max(moves[a]["net"] for a in "ARC")
        and all(
            z["stress"][key] > 0 for key in ("spaced", "two_months", "without_release")
        )
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("unexpected actual windows")
    cal, _ = sources(doc, books)
    series = decode(_verified(ROOT / DATA, doc["sources"][DATA]))
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g["windows"], series, cal)
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            out["checks"][k] = passes(z, k)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_rentturn"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final["independent_city_verified"] = False
    return final


if __name__ == "__main__":
    run(build)
