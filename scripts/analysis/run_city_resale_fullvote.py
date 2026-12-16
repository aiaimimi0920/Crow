"""Cross-market unanimity: separate direction and magnitude assessments."""

from .city_direction_metrics import hit, scores
from .city_fold_harness import run
from .city_resale_fullvote import ARMS, replay
from .city_reversal_metrics import paired
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_giveback import changed, stress
from .run_city_resale_pacebudget import REQUIRED, uncertainty
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pacebudget-20261215-v1.json"
PARENT_SHA = "227964ee72288e92a372979c71c69643c3f3da3b4ef4b10a7be79640ede17e90"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FULLVOTE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "4a4995e6924cbd7aaa12240a8c8b7fd80fe614b5d7e24379219c4e9d5fb1d180"


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    by = {
        "miss": [c for c in rows if not hit(c, "L")],
        "hit": [c for c in rows if hit(c, "L")],
        "up": [c for c in rows if c["observed_sign"] == 1],
        "down": [c for c in rows if c["observed_sign"] == -1],
        "allies": [c for c in rows if c["allies"] and changed(c, "P")],
    }
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NL" + ARMS},
        "moves": {
            a: paired(
                [c for c in rows if c["forecast_pct"][a] != c["forecast_pct"]["L"]],
                a,
                "L",
            )
            for a in ARMS
        },
        "by": {
            tag: {a: paired(cs, a, "L") for a in "PHDUBEJ"} for tag, cs in by.items()
        },
        "votes": {
            str(s): sum(
                w["cities"][next(iter(w["cities"]))]["remote_vote"] == s for w in seq
            )
            for s in (-1, 1)
        },
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "stress": stress(seq),
        **uncertainty(seq),
    }
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        if any(f[a] != prior[tag]["scores"][a] for a in "NL"):
            raise ValueError("different baseline")
    z["magnitude_passed"] = (
        all(
            z[tag]["scores"]["H"]["mae_pp"] < z[tag]["scores"]["L"]["mae_pp"]
            for tag in ("all", "recent")
        )
        and z["all"]["by"]["miss"]["H"]["mae_delta_pp"] <= 0
        and z["drop_two_H_sum"] < 0
        and all(row["H"]["mae_delta_pp"][1] < 0 for row in z["intervals"].values())
    )
    return z


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    results: dict[str, dict] = {}
    magnitude = []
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
                out["checks"][k] = (
                    gate(z, False)
                    and min(z["stress"][key] for key in ("spaced", "two_months")) > 0
                )
                magnitude.append(z["magnitude_passed"])
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fullvote"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, magnitude_passed=all(magnitude))
    return final


if __name__ == "__main__":
    run(build)
