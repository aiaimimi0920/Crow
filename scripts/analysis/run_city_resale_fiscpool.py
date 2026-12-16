"""Date-masked replay of the fiscal and nonbank deposit comparison."""

import json
from collections import Counter
from datetime import datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import run_city_resale_fiscpool_source as src
from .city_credit import schedule
from .city_direction import direction
from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_fiscpool import ARMS, replay
from .city_reversal_metrics import paired
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-paceplace-20261215-v1.json"
PARENT_SHA = "9a0281eab5bbcde9a103bee557e35a20c0cc2742ee7b78de3b79e0c11343b974"
SOURCE = "city-resale-fiscpool-source-20261215-v1.json"
SOURCE_SHA = "7d54ab27f220a87f97d8048436039018f806bfee329b90f4794287cbfa650e44"
SCRIPT = "scripts/analysis/run_city_resale_fiscpool_source.py"


def load(doc):
    facts = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    _verified(ROOT / SCRIPT, facts["script_sha256"])
    rows = src.reports()
    series = facts["series"]
    stamp = datetime.fromisoformat(facts["input_available_at"])
    if (
        facts["kind"] != "city_resale_fiscpool_source_v1"
        or facts["protocol_sha256"] != src.PROTOCOL_SHA
        or facts["parent_sha256"] != src.CREDIT_SHA
        or facts["historical_vintage_verified"] is not False
        or stamp.tzinfo != BEIJING
        or stamp > datetime.now(BEIJING)
        or list(series) != [r["observation_month"] for r in rows]
    ):
        raise ValueError("wrong source panel")
    streams: dict[str, list] = {k: [] for k in "FBC"}
    for r in rows:
        m = r["observation_month"]
        entry = series[m]
        if (
            not entry["F"]
            or entry["F"].keys() - {"monthly", "ytd"}
            or set(entry["B"])
            != (set(entry["F"]) if m >= "2015-01" and m != "2022-04" else set())
            or datetime.fromisoformat(r["input_available_at"]) > stamp
        ):
            raise ValueError("invalid deposit period")
        for k, stream in streams.items():
            items = r["flows"] if k == "C" else entry[k]
            if any(src.amount(v["text"]) != v for v in items.values()):
                raise ValueError("inconsistent PBC amounts")
            stream.append(
                {**r, "flows": items, "input_available_at": stamp.isoformat()}
            )
    doc["inputs"][SOURCE] = SOURCE_SHA
    doc["code_sha256"][SCRIPT] = facts["script_sha256"]
    return [
        {k: schedule(rs, stamp.date(), clock) for k, rs in streams.items()}
        for clock in ("publication_proxy", "retrieval")
    ], stamp.isoformat()


def market(seq, arm):
    calls = []
    for w in seq:
        v = w["evidence"]["votes"][arm]
        if not v:
            continue
        cs = w["cities"].values()
        old = direction(sum(c["forecast_sign"]["L"] for c in cs))
        y = direction(sum(c["observed_sign"] for c in cs))
        calls.append([w["origin"], w["evidence"]["month"], v, old, y])
    contrary = [x for x in calls if x[2] * x[3] < 0]
    return {
        "n": len(calls),
        "hits": sum(x[2] == x[4] for x in calls),
        "disagreements": contrary,
        "rescued": sum(x[2] == x[4] for x in contrary),
        "lost": sum(x[3] == x[4] for x in contrary),
    }


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cs),
        "months": len(seq),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
        "market": {a: market(seq, a) for a in "PFBCD"},
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {"all": summary(seq), "recent": summary(seq[-70:]), "stress": stress(seq)}
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][a] != prior[tag]["scores"][a] for a in "NL"):
            raise ValueError("benchmark drift")
    releases: Counter[str] = Counter()
    first: dict[tuple[str, str], int] = {}
    for w in seq:
        for k, c in w["cities"].items():
            if changed(c, "P"):
                v = c["forecast_sign"]["P"] * c["observed_sign"]
                m = w["evidence"]["month"]
                releases[m] += v
                first.setdefault((k, m), v)
    st = z["stress"]
    if releases.total() != z["all"]["moves"]["P"]["net"]:
        raise ValueError("report mismatch")
    st.update(
        by_report=dict(releases),
        without_report=releases.total() - max([0, *releases.values()]),
        without_year=releases.total() - max([0, *st["by_year"].values()]),
        first_report=sum(first.values()),
        unique=len(first),
    )
    return z


def passes(z, main):
    v = z["all"]["moves"]
    return gate(z, False) and (
        not main
        or (
            all(v["P"]["net"] > v[a]["net"] for a in ARMS[1:])
            and all(
                z["stress"][k] > 0
                for k in (
                    "without_report",
                    "without_year",
                    "spaced",
                    "two_months",
                    "first_report",
                )
            )
        )
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, src.PROTOCOL, src.PROTOCOL_SHA)
    doc["sources"][src.PROTOCOL] = src.PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual windows")
    cal, _ = sources(doc, books)
    panels, stamp = load(doc)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(
            g["windows"], g["groups"], cal, panels, {"initial": 2, "revision": 1}[s]
        )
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
        doc, results, PARENT, PARENT_SHA, src.PROTOCOL_SHA, "city_resale_fiscpool"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, fiscpool_available_at=stamp)
    return final


if __name__ == "__main__":
    run(build)
