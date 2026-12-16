"""Compare signed loan and off-balance-sheet flows by city and reporting period."""

import json
from collections import Counter
from datetime import date, datetime

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import run_city_resale_areaflow_source as src
from .city_direction_metrics import error, hit, scores
from .city_fold_harness import run
from .city_paired_study import intervals
from .city_resale_areaflow import ARMS, REGION, attribution, replay
from .city_reversal_metrics import paired
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes, pressure
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-peakslide-20261215-v1.json"
PARENT_SHA = "947dbcc656bf1074f1f4a4287c66a4c06d37d8804f0b8bddf218e1e9531e8042"
SOURCE = "city-resale-areaflow-source-20261215-v1.json"
SOURCE_SHA = "e70993ba6844ce756e7b91b2f6b89dcc852dd065fafa1e3bc3a035cd8228989b"
SCRIPT = "scripts/analysis/run_city_resale_areaflow_source.py"


def load(doc):
    facts = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    stamp = datetime.fromisoformat(facts["input_available_at"])
    series = facts["series"]
    if (
        facts["kind"] != "city_resale_areaflow_source_v1"
        or facts["protocol_sha256"] != src.PROTOCOL_SHA
        or facts["historical_vintage_verified"] is not False
        or facts["columns"] != src.COLUMNS
        or facts["unit"] != "CNY_100_million"
        or facts["parent_sha256"] != src.CREDIT_SHA
        or stamp.tzinfo != BEIJING
        or stamp > datetime.now(BEIJING)
        or list(series) != src.PERIODS
    ):
        raise ValueError("wrong provincial receipt")
    _verified(src.CREDIT, src.CREDIT_SHA)
    doc["inputs"][src.CREDIT.name] = src.CREDIT_SHA
    doc["inputs"][SOURCE] = SOURCE_SHA
    for path, h in ((SCRIPT, facts["script_sha256"]), (src.MAP, facts["map_sha256"])):
        _verified(ROOT / path, h)
        doc["code_sha256"][path] = h
    for m, row in series.items():
        d = max(row["published"], row["link_day"] or "", row["saved"])
        if (
            row["available"] != d
            or date.fromisoformat(d) > stamp.date()
            or m != src.period(row["title"])
            or set(row["values"]) != set(REGION.values())
            or any(
                len(v) != 4 or any(type(x) is not int for x in v)
                for v in row["values"].values()
            )
        ):
            raise ValueError("invalid province data")
    return series, stamp.isoformat()


def moved(c, a):
    return c["forecast_sign"][a] != c["forecast_sign"]["J"]


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NLJ" + ARMS},
        "pairs": {a + "-" + b: paired(rows, a, b) for a in ARMS for b in "NLJ"},
        "filter": paired(rows, "F", "P"),
        "added": {a: paired([c for c in rows if moved(c, a)], a, "J") for a in ARMS},
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    days = tuple(w["origin"] for w in seq)
    monthly = {
        a: np.array(
            [[(hit(c, a), error(c, a)) for c in w["cities"].values()] for w in seq]
        ).sum(axis=1)
        for a in "NLJPWF"
    }
    pairs = {a + "-" + b: (a, b) for a in "PWF" for b in "NLJ"}
    deltas = {p: monthly[a] - monthly[b] for p, (a, b) in pairs.items()}
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "attribution": {a: attribution(seq, a) for a in "PWF"},
        "states": dict(Counter(w["credit"]["state"] for w in seq)),
        "pressure": {p: pressure(seq, a, b) for p, (a, b) in pairs.items()},
        "intervals": intervals(days, deltas, len(seq) * len(members)),
    }
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][k] != prior[tag]["scores"][k] for k in "NLJ"):
            raise ValueError("different anchors")
    for a, h in z["attribution"].items():
        if h["net"] != z["all"]["added"][a]["net"]:
            raise ValueError("attribution mismatch")
    return z


def approved(z, a):
    return passes(z, a) and z["attribution"][a]["drop_one_table"] > 0


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, src.PROTOCOL, src.PROTOCOL_SHA)
    doc["sources"][src.PROTOCOL] = src.PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    series, stamp = load(doc)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[s], series)
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "bill_checks": {},
            "first_checks": {},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = approved(z, "P")
                out["bill_checks"][k] = approved(z, "W")
                out["first_checks"][k] = approved(z, "F")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, src.PROTOCOL_SHA, "city_resale_areaflow"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        areaflow_available_at=stamp,
        independent_city_verified=False,
        bill_passed=all(all(v["bill_checks"].values()) for v in results.values()),
        first_passed=all(all(v["first_checks"].values()) for v in results.values()),
    )
    return final


if __name__ == "__main__":
    run(build)
