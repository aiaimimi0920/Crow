"""Recheck both credit arms after restoring explicitly residential Beijing signatures."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_contract_finance import flags, volume
from .city_direction import direction
from .city_direction_metrics import scores
from .city_reversal_metrics import paired
from .run_city_contract_dilution import classify
from .run_city_contract_finance import START, contracts
from .run_city_cycle_stress import join
from .run_city_regime import _verified

DOCS = ROOT / "docs/analysis/six-month"
PROTOCOL = DOCS / "CITY_CONTRACT_GAPS_PROTOCOL_20261213.md"
PROTOCOL_SHA = "480548391c79124063df17f52752b10124edb0b807a7fce9f2e0689dfc6bcc02"
SOURCE = DOCS / "CITY_CONTRACT_GAPS_SOURCES_20261213.csv"
SOURCE_SHA = "27daf724dd5c6032ee40ecf44e05105a79c6ceee7049cffedc8fde8335f50444"
PARENT = OUTPUT_ROOT / "city-contract-dilution-20261213-v1.json"
PARENT_SHA = "09bf26ea5f62bd7e20d0d5e7431785ffc8daed871913be3584b478e4f2ea68f6"
ARMS = ("volume", "M", "strong", "diluted", "latest")


def supplement(original: dict, rows: list[dict], mode: str) -> dict:
    result = {k: list(v) for k, v in original.items()}
    for r in rows:
        m = date.fromisoformat(r["observation_month"] + "-01")
        if m in original or date.fromisoformat(r["public_by_day"]) < add_months(m, 1):
            raise ValueError("not a published missing month")
        parts = r["kind"] == "parts"
        if parts and int(r["units"]) != 13297 + 1052:
            raise ValueError("unreconciled split month")
        if mode == "direct" and r["verification"] != "direct":
            continue
        if parts and mode not in ("range", "split"):
            continue
        if mode == "split" and m == date(2024, 9, 1) and not parts:
            continue
        result.setdefault(m, []).append(r)
    return result


def project(w: dict, city: str, data: dict, original: bool) -> dict:
    c = w["cities"][city]
    n = c["forecast_pct"]["N"]
    info = c["local"]
    detail = {}
    votes = {}
    if info:
        at = w["issued_on"]
        first = date.fromisoformat(w["origin"]).replace(day=1)
        months = [add_months(first, j) for j in range(-8, 0)]
        v = volume(data[city], months[:-1], at, False)
        recent = volume(data[city], months[1:], at, False)
        loan = info["loan"]
        base = flags(v, loan)
        reverse = classify(v, loan)
        votes = {
            "volume": base["volume"],
            "M": base.get("M", False),
            "strong": base.get("B", False),
            "diluted": reverse["strict"],
            "latest": flags(recent, {"state": "unused"})["volume"],
        }
        unchanged = original or city == "深圳" or info["units"] is not None
        if unchanged and (v != info["units"] or reverse["strict"] != info["strict"]):
            raise ValueError("changed original data")
        detail = {
            "units": v,
            "latest_units": recent,
            "paired": base["paired"],
            "category": reverse["category"],
            "eligible": c["eligible"],
        }
    pred = {
        "N": n,
        **{k: -n / 2 if c["eligible"] and votes.get(k) else n for k in ARMS},
    }
    if (original or city != "北京") and pred["diluted"] != c["forecast_pct"]["B"]:
        raise ValueError("changed reference")
    return {
        **detail,
        "origin": w["origin"],
        "issued_on": w["issued_on"],
        "forecast_pct": pred,
        "forecast_sign": {k: direction(v) for k, v in pred.items()},
        "observed_sign": c["observed_sign"],
        "observed_pct": c["observed_pct"],
    }


def local(rows: list[dict], key: str) -> dict:
    calls = []
    blocks: list[int] = []
    last = -6
    for i, c in enumerate(rows):
        if c["forecast_sign"][key] == c["forecast_sign"]["N"]:
            continue
        if i - last >= 6:
            blocks.append(0)
        last = i
        blocks[-1] += c["observed_sign"]
        calls.append((c["origin"], c["observed_sign"]))
    return {
        "calls": calls,
        "net": sum(blocks),
        "drop_best": sum(blocks) - max([0, *blocks]),
        "earlier": paired(rows[:-5], key, "N"),
    }


def assess(parent: dict, stage: str, data: dict, original: bool) -> dict:
    proxy = parent["publication_proxy"]
    primary = proxy["primary"][stage]["windows"]
    joint = join(proxy, stage)
    cache = {
        (w["origin"], city): project(w, city, data, original)
        for panel in proxy.values()
        for w in panel[stage]["windows"]
        for city in w["cities"]
    }
    panels = {}
    for name, group in (
        ("primary", primary),
        ("external", proxy["external"][stage]["windows"]),
        ("joint", joint),
    ):
        cells = [cache[w["origin"], k] for w in group for k in w["cities"]]
        panels[name] = {k: scores(cells, k) for k in ("N", *ARMS)}
        old = parent["joint"][stage] if name == "joint" else proxy[name][stage]
        if panels[name]["N"] != old["all"]["scores"]["N"]:
            raise ValueError("changed full denominator")
    bj = [cache[w["origin"], "北京"] for w in joint if w["origin"] >= START]
    return {
        "panels": panels,
        "available": sum(c["units"] is not None for c in bj),
        "latest_available": sum(c["latest_units"] is not None for c in bj),
        "paired": sum(c["paired"] for c in bj),
        "beijing": {k: local(bj, k) for k in ARMS},
        "history": bj,
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**parent["sources"], **parent["code_sha256"]}.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    rows = list(csv.DictReader(_verified(SOURCE, SOURCE_SHA).decode().splitlines()))
    base = contracts.observations()
    result = {}
    for mode in ("original", "signed", "range", "split", "direct"):
        data = dict(base)
        if mode != "original":
            data["北京"] = supplement(base["北京"], rows, mode)
        result[mode] = {
            s: assess(parent, s, data, mode == "original")
            for s in ("initial", "revision")
        }
    path = "scripts/analysis/run_city_contract_gaps.py"
    return {
        "kind": "city_contract_gaps_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "sources": {
            **parent["sources"],
            SOURCE.relative_to(ROOT).as_posix(): SOURCE_SHA,
        },
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            path: sha256((ROOT / path).read_bytes()).hexdigest(),
        },
        "publication_proxy": result,
        "first_retrieval": parent["first_retrieval"],
        "supplement_checked_on": "2026-12-13",
        "verified_forecast_accuracy": None,
        "historical_vintage_verified": False,
        "sensitivity_only": True,
        "passed": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    raw = (
        json.dumps(build(), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
