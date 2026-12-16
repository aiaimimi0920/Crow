"""Replay both issue clocks and report a hindsight-only shared-trigger ceiling."""

import csv
from datetime import datetime, timedelta
from urllib.parse import quote

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_volscope as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-volguard-20261215-v1.json"
PARENT_SHA = "83e3035fe79a76979cd2a9f46a3b5578cb00a12c202966185170d655d6841e74"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOLSCOPE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "92487809a707b0eb61631716d4fc7141714753d73ff33dde75cd371db8fbe430"
NEWS = "docs/analysis/six-month/CITY_RESALE_VOLSCOPE_NEWS_20261215.csv"
QUERIES = "docs/analysis/six-month/CITY_RESALE_VOLSCOPE_QUERIES_20261215.csv"
FILES = {
    NEWS: "6de4c63f385b1308cb36a8542d7a9102111b2e8681d2e0c83cbbd2357f4f1264",
    QUERIES: "781525b371def4cf0609cc1eaa2283922f6aca2e26bee543fce608703f749ddc",
}


def evidence(cache=None):
    raw = {
        f: list(
            csv.DictReader(_verified(ROOT / f, h).decode().splitlines(), strict=True)
        )
        for f, h in FILES.items()
    }
    terms = {"二手住宅 网签", "二手房 成交 套", "二手住房 交易"}
    seen = {}
    ids = set()
    for r in raw[QUERIES]:
        k, start, end, term = (r[f] for f in ("city", "start", "end", "term"))
        url = (
            "https://sou.chinanews.com.cn/search.do?q="
            + quote(k + " " + term)
            + "&ps=10&start=0&dateType=&startDate="
            + start
            + "&endDate="
            + end
        )
        if url != r["url"] or start >= end:
            raise ValueError("invalid search period")
        seen.setdefault((k, start, end), set()).add(term)
        if r["ids"]:
            ids.update(r["ids"].split("|"))
        if cache is not None:
            prefix = "early" if start == "2017-09-01" else ""
            _verified(
                cache / (prefix + k + term.replace(" ", "-") + ".htm"), r["sha256"]
            )
    if any(v != terms for v in seen.values()) or len(seen) != 7:
        raise ValueError("incomplete search")
    for r in raw[NEWS]:
        if not r["exclusion"] or not r["url"].endswith("/" + r["id"] + ".shtml"):
            raise ValueError("unreviewed article")
        ids.remove(r["id"])
        if cache is not None:
            _verified(cache / (r["id"] + ".shtml"), r["sha256"])
    times = [
        datetime.fromisoformat(r["retrieved"]) for rows in raw.values() for r in rows
    ]
    if ids or any(t.utcoffset() != timedelta(hours=8) for t in times):
        raise ValueError("article coverage or clock mismatch")
    return {k[0] for k in seen}, max(times).isoformat()


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, **FILES})
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    six, stamp = evidence()
    results: dict[str, dict] = {}
    logs = {}
    for s, g in doc["publication_proxy"].items():
        tape, moves = model.replay(g, cal, {"initial": 2, "revision": 1}[s])
        if max(w["issued_on"] for w in tape) >= stamp[:10]:
            raise ValueError("review acquisition date")
        log = logs[s] = model.score(moves, tape, cal)
        pools = model.groups(g["groups"])
        stats = {k: model.audit(log, v) for k, v in pools.items()}
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": stats,
            "ledger": log,
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = out["results"][k] = report(seq, members, g["results"][k])
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P")
                effects = model.audit(
                    [
                        r
                        for r in log
                        if k == "primary" or r["origin"] >= seq[0]["origin"]
                    ],
                    members,
                )["effects"]
                if any(
                    effects[a]["net"] != z["all"]["pairs"][a + "-J"]["net"]
                    for a in effects
                ):
                    raise ValueError("unmatched group totals")
        for k in ("transfer", "market16"):
            v = stats[k]
            p = v["effects"]["P"]
            out["checks"][k + "_repeat"] = (
                p["net"] > max(0, v["effects"]["A"]["net"])
                and p["error_delta"] <= 0
                and v["drop"] > 0
            )
        out["checks"]["independent"] = False
    touched = {r["city"] for log in logs.values() for r in log}
    if (
        touched - set(model.LOCAL) != six
        or results["initial"]["groups"] != results["revision"]["groups"]
    ):
        raise ValueError("different scope")
    pools = model.groups(results["initial"]["groups"])
    pools["six"] = sorted(six)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_volscope"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        post_hoc=True,
        independent_city_verified=False,
        volscope_checked_at=stamp,
        hindsight_only={
            k: model.envelope(logs, sorted(touched.intersection(v)))
            for k, v in pools.items()
        },
    )
    return final


if __name__ == "__main__":
    run(build)
