"""Hold three panels and the local estimator constant across calendar eras."""

from collections import Counter

from .city_direction_metrics import hit
from .city_early_cross_source import EXTRA, PEERS
from .city_fold_harness import run
from .city_resale_twinbase import replay, summary
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-twincycle-20261215-v1.json"
PARENT_SHA = "015d25b9fa0d24c6c0e6c24d5a88d1f129ac9fcff8cf28049c5fb50e0924a9be"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TWINBASE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "41d81cca71155ae1a25ccc8e1fcac5b5b18552b2b78187a55099d43ccc00a883"


def report(tape, keys, fixed):
    seq = [
        {**w, "cities": {k: w["cities"][k] for k in keys}}
        for w in (tape if fixed else tape[19:])
    ]
    z = {"all": summary(seq), "recent": summary(seq[-70:]), "stress": stress(seq)}
    if fixed:
        z.update(
            early=summary(seq[:9]), bridge=summary(seq[9:19]), common=summary(seq[19:])
        )
    monthly: Counter[str] = Counter()
    for w in seq:
        for c in w["cities"].values():
            if changed(c, "P"):
                monthly[w["reference_month"]] += int(hit(c, "P")) - int(hit(c, "L"))
    z["stress"].update(
        by_release=dict(monthly),
        without_release=monthly.total() - max([0, *monthly.values()]),
    )
    return z


def passes(z, k):
    if not gate(z, False):
        return False
    moves = z["all"]["moves"]
    return k not in ("other48", "market16") or (
        moves["P"]["net"] > max(moves[a]["net"] for a in "AB")
        and all(
            z["stress"][key] > 0 for key in ("spaced", "two_months", "without_release")
        )
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual windows")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g, cal)
        groups = {k: v for k, v in g["groups"].items() if not k.startswith("early")}
        groups.update(fixed31=EXTRA, fixed13=PEERS)
        out = results[s] = {
            "windows": tape,
            "groups": groups,
            "results": {},
            "checks": {},
        }
        for k, keys in groups.items():
            fixed = k.startswith("fixed")
            z = report(tape, keys, fixed or k == "primary")
            old = g["results"][k.replace("fixed", "early")]
            for tag in ("early", "bridge") if fixed else ("all", "recent"):
                for a, b in zip("NLI", "NLP", strict=True):
                    if z[tag]["scores"][a] != old[tag]["scores"][b]:
                        raise ValueError("unmatched prior")
            out["results"][k] = z
            if not fixed:
                out["checks"][k] = passes(z, k)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_twinbase"
    )
    final.update(
        news_available_at=doc["news_available_at"],
        bands_available_at=doc["bands_available_at"],
        early_price_available_at=doc["early_price_available_at"],
        independent_city_verified=False,
    )
    return final


if __name__ == "__main__":
    run(build)
