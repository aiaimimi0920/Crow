"""Compare actual cross-market calls to finite-population election expectations."""

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_votesize import ARMS, expected, replay
from .city_reversal_metrics import paired
from .run_city_resale_giveback import changed, stress
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fullvote-20261215-v1.json"
PARENT_SHA = "3284d51ce3a81a40e69301cc8271174b73269571e60c82688e3095b11970d7fa"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOTESIZE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "da2c28a2bd7123c62ffc2e8236f8248a92e4c689c140a97261aca26582729047"


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    blocked = [c for c in rows if changed(c, "A") and not changed(c, "M")]
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in rows if changed(c, a)], a, "L") for a in ARMS},
        "blocked": paired(blocked, "A", "L"),
        "expected": expected(rows),
    }


def pressure(seq, arm):
    def as_p(c):
        return {
            **c,
            **{
                key: {**c[key], "P": c[key][arm]}
                for key in ("forecast_sign", "forecast_pct")
            },
        }

    z = stress(
        [{**w, "cities": {k: as_p(c) for k, c in w["cities"].items()}} for w in seq]
    )
    years = z["by_year"]
    z["drop_two_years"] = sum(sorted([0, 0, *years.values()])[:-2])
    return z


def passes(z, arm):
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        for a in "NL":
            if (
                f[arm]["hits"] < f[a]["hits"] + int(tag == "all")
                or f[arm]["mae_pp"] > f[a]["mae_pp"]
                or f[arm]["directional_n"] < f[a]["directional_n"]
            ):
                return False
    return (
        min(z["pressure"][arm][k] for k in ("spaced", "two_months", "drop_two_years"))
        > 0
    )


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "pressure": {a: pressure(seq, a) for a in "MP"},
    }
    for tag in ("all", "recent"):
        a = z[tag]
        if any(a["scores"][k] != prior[tag]["scores"][k] for k in "NLM"):
            raise ValueError("different scores")
        if a["moves"]["A"]["net"] != a["moves"]["M"]["net"] + a["blocked"]["net"]:
            raise ValueError("unmatched vetoes")
    z["stress"] = z["pressure"]["P"]
    return z


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    results: dict[str, dict] = {}
    majority = []
    for s, g in doc["publication_proxy"].items():
        tape = replay(g)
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
                majority.append(passes(z, "M"))
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_votesize"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, majority_passed=all(majority))
    return final


if __name__ == "__main__":
    run(build)
