"""Replay four-week resale flows inferred from cumulative area."""

import json
from datetime import date, datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_turnspan as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_weekly_turnover import LINK, ZONE, calendar
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_turnspan_source import PROTOCOL, PROTOCOL_SHA, TARGETS, reports
from .run_city_volume_chain import TABLE, TABLE_SHA
from .run_city_weekly_turnover import SOURCE, SOURCE_SHA

PARENT = "city-resale-flowchain-20261214-v1.json"
PARENT_SHA = "4799bc65066a4078ba24fbfb0bca0121066efb3bf280e562843c0bf45f18c984"
FACTS = "city-resale-turnspan-source-20261214-v1.json"
FACTS_SHA = "2b5a08aded6e0512be08c28bdfa6ee0a010e871afb018671102e80fb3f3d9b43"


def load(doc):
    prior = "city-volume-chain-20261213-v1.json"
    digest = "fe8b8e52d5fbdd0308be849f3190416ee2bb824d0732b377b3e74507d75db3f5"
    saved = json.loads(_verified(OUTPUT_ROOT / prior, digest))
    for module in ("city_volume_chain", "run_city_volume_chain"):
        path = f"scripts/analysis/{module}.py"
        h = saved["code_sha256"][path]
        _verified(ROOT / path, h)
        doc["code_sha256"][path] = h
    doc["inputs"][prior] = digest
    facts = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    script = "scripts/analysis/run_city_resale_turnspan_source.py"
    _verified(ROOT / script, facts["script_sha256"])
    stamp = datetime.fromisoformat(facts["input_available_at"])
    if (
        facts["protocol_sha256"] != PROTOCOL_SHA
        or facts["table_sha256"] != TABLE_SHA
        or facts["historical_vintage_verified"]
        or stamp.tzinfo != ZONE
        or stamp.date() <= date(2026, 4, 30)
    ):
        raise ValueError("unverified turnover extraction")
    doc["inputs"][FACTS] = FACTS_SHA
    doc["code_sha256"][script] = facts["script_sha256"]
    doc["sources"][TABLE.relative_to(ROOT).as_posix()] = TABLE_SHA
    anchors = calendar(_verified(SOURCE, SOURCE_SHA))
    rows = {}
    for r, f in zip(reports(), facts["sources"], strict=True):
        link = LINK.fullmatch(r["url"])
        if (
            not link
            or link[1] != f["code"]
            or link[1] in rows
            or r["sha256"] != f["sha256"]
            or r["vendor"] not in ("wind", "ifind")
        ):
            raise ValueError("unmatched volume table")
        day = max(
            r["listed"],
            date.fromisoformat(r["file_day"]),
            date.fromisoformat(r["cover"]),
            datetime.fromtimestamp(int(link[2]) / 1000, ZONE).date(),
        )
        if day < r["end"] or datetime.fromisoformat(r["verified_at"]) > stamp:
            raise ValueError("inconsistent table clock")
        for k, v in f["cities"].items():
            if (
                k not in TARGETS
                or len(v) != 4
                or not all(type(q) is int for q in v)
                or min(v[0], v[2]) <= 0
                or min(v[1], v[3]) <= -100
            ):
                raise ValueError("invalid span values")
        rows[link[1]] = {
            **f,
            "vendor": r["vendor"],
            "end": r["end"],
            "listed": r["listed"],
            "ready": day,
        }
    series = {}
    for t, a in anchors.items():
        w = model.window(rows, a["code"], date.fromisoformat(t + "-12"))
        if w:
            series[t] = {k: model.evidence(w, k) for k in TARGETS}
    return series


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    series = load(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D"},
        [(pair, series) for pair in calendars(doc, books)],
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_turnspan"
    )


if __name__ == "__main__":
    run(build)
