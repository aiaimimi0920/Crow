"""Date-masked replay of the share-versus-flow comparison."""

import json
from collections import Counter
from datetime import datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import run_city_resale_loanslice_source as src
from .city_credit import schedule
from .city_direction import direction
from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_loanslice import ARMS, replay
from .city_reversal_metrics import paired
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fiscpool-20261215-v1.json"
PARENT_SHA = "cb7dc023db99c2c716b734f7b195e4f52bdd1d5cba4684619ed92b1768c1a599"
SOURCE = "city-resale-loanslice-source-20261215-v1.json"
SOURCE_SHA = "7b63134202decc66ef4866f86f059297d163d1e1f433b01f89d56964bb19d0f8"
SCRIPT = "scripts/analysis/run_city_resale_loanslice_source.py"


def load(doc):
    facts = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    _verified(ROOT / SCRIPT, facts["script_sha256"])
    rows = src.reports()
    series = facts["series"]
    stamp = datetime.fromisoformat(facts["input_available_at"])
    if (
        facts["kind"] != "city_resale_loanslice_source_v1"
        or facts["protocol_sha256"] != src.PROTOCOL_SHA
        or facts["parent_sha256"] != src.CREDIT_SHA
        or facts["historical_vintage_verified"] is not False
        or stamp.tzinfo != BEIJING
        or stamp > datetime.now(BEIJING)
        or list(series) != [r["observation_month"] for r in rows]
    ):
        raise ValueError("wrong source panel")
    streams: dict[str, list] = {k: [] for k in "CT"}
    for r in rows:
        m = r["observation_month"]
        entry = series[m]
        if (
            entry.keys() != r["flows"].keys()
            or datetime.fromisoformat(r["input_available_at"]) > stamp
        ):
            raise ValueError("invalid credit period")
        for k, stream in streams.items():
            items = r["flows"] if k == "C" else entry
            for v in items.values():
                match = src.AMOUNT.fullmatch(v["text"])
                if not match or src.credit._amount(*match.groups()) != v:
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


def market(seq):
    calls = []
    for w in seq:
        e = w["evidence"]
        if e["state"] != "conflict":
            continue
        cs = w["cities"].values()
        old = direction(sum(c["forecast_sign"]["L"] for c in cs))
        y = direction(sum(c["observed_sign"] for c in cs))
        calls.append([w["origin"], e["month"], e["s"], old, y])
    return {
        "n": len(calls),
        "reports": len({x[1] for x in calls}),
        "ledger": calls,
        "share": sum(x[2] == x[4] for x in calls),
        "credit": sum(-x[2] == x[4] for x in calls),
        "L": sum(x[3] == x[4] and x[3] != 0 for x in calls),
    }


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cs),
        "months": len(seq),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
        "market": market(seq),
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
            all(v["P"]["net"] > v[a]["net"] for a in "TASC")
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
        doc, results, PARENT, PARENT_SHA, src.PROTOCOL_SHA, "city_resale_loanslice"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, loanslice_available_at=stamp)
    return final


if __name__ == "__main__":
    run(build)
