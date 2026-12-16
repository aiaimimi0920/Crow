"""Replay the locked pressure study with seven table-and-text proven additions."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from hashlib import sha256
from itertools import pairwise

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.city_reference import Tables

from .city_barometer import calendars
from .city_pressure import timeline
from .city_pressure_metrics import checks, evaluate, market_scores, probability_gate
from .city_relative import GAP
from .city_sales import FIELDS, calendar
from .city_sales_source import extract, prose, release, source
from .run_city_crosscheck import inputs
from .run_city_exposure import BASE, FILES
from .run_city_horizon_weight import price_calendar
from .run_city_pressure import LEDGER as AGREEMENT
from .run_city_regime import _verified
from .run_city_sales import SOURCE
from .run_city_sales_source import GAPS, MONTHS
from .run_city_turn_gate import DATA, REGIONAL

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PRESSURE_GAP_PROTOCOL_20261213.md"
PROTOCOL_SHA = "fd88bf2521e4380d5fba52930e28e8f0e059a76c4dea1ff05b7bfab42eb2eaa4"
LEDGER = OUTPUT_ROOT / "city-pressure-20261213-v1.json"
LEDGER_SHA = "a2534e09b6c6255a3187e2e4860b409b8e7ea903016c4cccc758e8a74cf6a0c5"
FOLDER = OUTPUT_ROOT / "nbs-pressure-recovery-20261213-v1"
INDEX_SHA = "31b7460d98474c7b9530303e40e15796b714818c1f5c208598328c3d6803075e"
CHECKED = "2026-12-13T07:04:31+08:00"


def review(raw: bytes, month: str, info: dict) -> dict:
    if (
        source(info["url"]) != "nbs"
        or sha256(raw).hexdigest() != info["sha256"]
        or datetime.fromisoformat(info["taken_at"]) > datetime.fromisoformat(CHECKED)
    ):
        raise ValueError("unverified release")
    page = Tables()
    page.feed(raw.decode("utf-8-sig"))
    page.close()
    if month == "2013-03":
        day = release(page, date(2013, 3, 1), "nbs")
        if (
            day != date(2013, 4, 15)
            or "按揭" in page.text
            or "住宅销售面积增长41.2%" not in page.text
            or not any(
                r[:1] == ["商品房销售面积（万平方米）"]
                and following[:1] == ["其中：住宅"]
                and following[-1] == "41.2"
                for _, rows in page.tables
                for r, following in pairwise(rows)
            )
        ):
            raise ValueError("reassess partial March report")
        return {
            "observation_month": month,
            "public_by_day": str(day),
            "source_url": info["url"],
            "snapshot_sha256": info["sha256"],
            "retrieved_at": info["taken_at"],
            "input_available_at": CHECKED,
            FIELDS[0]: 412,
            FIELDS[1]: None,
        }
    row = extract(raw, month, info)
    if tuple(row[k] for k in FIELDS) != prose(page.text):
        raise ValueError("text and table disagree")
    return {**row, "input_available_at": CHECKED}


def merge(old: list[dict], recovered: list[dict]) -> list[dict]:
    if (
        tuple(r["observation_month"] for r in old) != MONTHS
        or tuple(r["observation_month"] for r in recovered) != GAPS
        or recovered[0][FIELDS[1]] is not None
        or any(type(r[k]) is not int for r in recovered[1:] for k in FIELDS)
    ):
        raise ValueError("changed recovery coverage")
    return sorted(old + recovered[1:], key=lambda r: r["observation_month"])


def changes(before: list[dict], after: list[dict]) -> dict:
    votes, estimates = [], []
    flips: dict[str, list] = {k: [] for k in "NBXYZTR"}
    for x, y in zip(before, after, strict=True):
        if any(x[k] != y[k] for k in ("origin", "issued_on", "side", "training")):
            raise ValueError("changed schedule or training outcomes")
        if any(
            x["evidence"][k] != y["evidence"][k] for k in ("credit", "money", "quarter")
        ):
            raise ValueError("unexpected external change")
        a, b = (w["evidence"]["sides"]["S"] for w in (x, y))
        if a != b:
            votes.append([x["origin"], a, b])
        if x["probabilities"] != y["probabilities"]:
            estimates.append(x["origin"])
        for k, dates in flips.items():
            if x["flips"][k] != y["flips"][k]:
                dates.append(x["origin"])
    return {"votes": votes, "estimates": estimates, "flips": flips}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    ledger = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = ledger["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    code["scripts/analysis/run_city_pressure_gap.py"] = sha256(
        (ROOT / "scripts/analysis/run_city_pressure_gap.py").read_bytes()
    ).hexdigest()
    index = json.loads(_verified(FOLDER / "index.json", INDEX_SHA))
    if tuple(index) != GAPS:
        raise ValueError("unexpected archive months")
    recovered = [
        review(_verified(FOLDER / f"report-{m}.html", info["sha256"]), m, info)
        for m, info in index.items()
    ]
    fingerprints = ledger["inputs"].copy()
    wanted = {
        p.name for p in (DATA, REGIONAL, SOURCE, BASE, AGREEMENT, *FILES.values())
    }
    docs = {}
    for name, digest in fingerprints.items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)
    old = docs[SOURCE.name]["sources"]
    all_rows = merge(old, recovered)
    ref, _ = calendars(docs[DATA.name]["sources"], docs[REGIONAL.name]["sources"])
    _, reports, _, _ = inputs()
    market, updates = {}, {}
    proxy: dict[str, dict] = {name: {} for name in FILES}
    prices = {k: price_calendar(k, docs[p.name]["sources"]) for k, p in FILES.items()}
    for stage in GAP:
        schedule = docs[BASE.name]["publication_proxy"]["primary"][stage]["windows"]
        if any(
            day <= date.fromisoformat(schedule[-1]["issued_on"])
            for day, _ in calendar(all_rows, "retrieval").values()
        ):
            raise ValueError("actual coverage has changed")
        before = ledger["market"][stage]["windows"]
        once = timeline(
            ref,
            stage,
            schedule,
            reports,
            calendar(old + [recovered[-1]], "publication_proxy"),
        )
        calls = timeline(
            ref, stage, schedule, reports, calendar(all_rows, "publication_proxy")
        )
        updates[stage] = {
            "august_only": changes(before, once),
            "all": changes(before, calls),
        }
        market[stage] = market_scores(ref, calls)
        for k, cal in prices.items():
            parent = docs[AGREEMENT.name]["publication_proxy"][k][stage]
            proxy[k][stage] = evaluate(cal, calls, parent)
    gates = {k: checks(p) for k, p in proxy.items()}
    risk = {k: probability_gate(p) for k, p in {**proxy, "market": market}.items()}
    main = ("primary", "external")
    return {
        **ledger,
        "kind": "resale_pressure_sales_recovery_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {
            **fingerprints,
            LEDGER.name: LEDGER_SHA,
            FOLDER.name + "/index.json": INDEX_SHA,
        },
        "code_sha256": code,
        "numpy_version": np.__version__,
        "first_retrieval": {**ledger["first_retrieval"], "recovery": CHECKED[:10]},
        "recovered": recovered,
        "sales_sources": all_rows,
        "changes": updates,
        "publication_proxy": proxy,
        "market": market,
        "checks": gates,
        "risk_checks": risk,
        "passed": all(all(gates[k].values()) for k in main),
        "risk_passed": all(risk[k] for k in (*main, "market")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    raw = (
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), result["passed"], result["risk_passed"])


if __name__ == "__main__":
    main()
