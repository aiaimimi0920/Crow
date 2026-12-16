"""Compare maturity splits with the single-release ledger at identical origins."""

from collections import Counter
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_zjvintage import ARMS, DIGEST, REGION, ledger, replay
from .city_resale_zjvintage_source import OUTPUT
from .city_reversal_metrics import paired
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_twincycle import combine

PARENT = "city-resale-provincesave-20261215-v1.json"
PARENT_SHA = "1e52fef775337f22f5d5c7d5bba4d6fbee6f33f88bd39bede1f1475ca1c24f01"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ZJVINTAGE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "e7ed117c4352f38b340bae2b4c221e41830a71f36847d160981adc06311ecd8f"


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    pool = [(w["reports"], c) for w in seq for c in w["cities"].values() if c["bull"]]
    return {
        "n": len(cs),
        "months": len(seq),
        "bull": len(pool),
        "available": {
            a: sum(r[a]["state"] == "ok" for r, c in pool) for a in ("latest", "O", "F")
        },
        "added": sum(
            r["latest"]["state"] == "ok" and r["O"]["state"] != "ok" for r, c in pool
        ),
        "missed": sum(
            r["latest"]["state"] == "ok" and c["observed_sign"] < 0 for r, c in pool
        ),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {"all": summary(seq), "recent": summary(seq[-70:]), "stress": stress(seq)}
    if prior:
        for tag in ("all", "recent"):
            if any(z[tag]["scores"][a] != prior[tag]["scores"][a] for a in "NL"):
                raise ValueError("different benchmark")
    releases: Counter[str] = Counter()
    for w in seq:
        for c in w["cities"].values():
            if changed(c, "P"):
                releases[w["reports"]["end"]] -= c["observed_sign"]
    z["stress"].update(
        by_report=dict(releases),
        without_report=releases.total() - max([0, *releases.values()]),
    )
    return z


def passes(z):
    v = z["all"]["moves"]
    return gate(z, False) and all(v["P"]["net"] > v[a]["net"] for a in "MQB")


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, OUTPUT: DIGEST})
    path = "scripts/analysis/city_resale_zjvintage_source.py"
    doc["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("unexpected actual windows")
    cal, _ = sources(doc, books)
    prices, _ = combine(doc, books, cal)
    panel = ledger()
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        if doc["province_first_taken"] <= max(w["issued_on"] for w in g["windows"]):
            raise ValueError("review actual windows")
        tape = replay(
            g["windows"], cal, prices, panel, {"initial": 2, "revision": 1}[s]
        )
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "regional": {},
        }
        for k, members in g["groups"].items():
            out["results"][k] = report(
                tape if k == "primary" else tape[19:], members, g["results"][k]
            )
        for k in REGION:
            z = report(tape if k == "温州" else tape[19:], [k], None)
            out["regional"][k] = z
            out["checks"][k] = passes(z)
        group = report(tape[19:], REGION, None)
        out["regional"]["common"] = group
        out["checks"]["stress"] = all(
            group["stress"][k] > 0 for k in ("spaced", "two_months", "without_report")
        )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_zjvintage"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        province_first_taken=doc["province_first_taken"],
    )
    return final


if __name__ == "__main__":
    run(build)
