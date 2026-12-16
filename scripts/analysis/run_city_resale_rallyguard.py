"""Compare annual local protection against the same candidate set and vote clocks."""

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_rallyguard import ARMS, contrast, earliest, replay
from .city_reversal_metrics import paired
from .run_city_resale_giveback import changed
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_votesize import passes, pressure

PARENT = "city-resale-votetwin-20261215-v1.json"
PARENT_SHA = "2f20a065d3875fcbf5290883dc8dbe28f8e34db8f8a00167283239d8f90c03d6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RALLYGUARD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "f984270dc7c255cc0c15ca09ccdbb8d30f89e61e1ba10f07e04ad5b405d3a672"


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in rows if changed(c, a)], a, "L") for a in ARMS},
        "selection": contrast(seq),
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "pressure": {"P": pressure(seq, "P")},
    }
    z["stress"] = z["pressure"]["P"]
    for tag in ("all", "recent"):
        a = z[tag]
        if (
            any(a["scores"][k] != prior[tag]["scores"][k] for k in "NL")
            or a["scores"]["J"] != prior[tag]["scores"]["P"]
        ):
            raise ValueError("different paired scores")
        h = a["selection"]
        if (
            a["moves"]["P"]["net"] - a["moves"]["D"]["net"]
            != h["protected_right"] - h["protected_wrong"]
        ):
            raise ValueError("protected cases not reconciled")
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    pairs = calendars(doc, books)
    results: dict[str, dict] = {}
    tapes = {}
    for s, g in doc["publication_proxy"].items():
        tape = tapes[s] = replay(g, pairs)
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_rallyguard"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        earliest={
            k: earliest(tapes, members)
            for k, members in results["initial"]["groups"].items()
        },
    )
    return final


if __name__ == "__main__":
    run(build)
