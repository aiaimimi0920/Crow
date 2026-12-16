"""Pair Shenzhen effective listings with recorded contract starts, not transfers."""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import date
from hashlib import sha256
from math import fsum

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .run_city_contract_transfer import growth, observations
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_liquidity import focus as overview
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SHENZHEN_LISTINGS_PROTOCOL_20261213.md"
PROTOCOL_SHA = "a74479c5cbde0f5bb7897f9b7b9c158db5a08ad70fd41da89d86c30acfb29a59"
SOURCE = ROOT / "docs/analysis/six-month/CITY_SHENZHEN_LISTINGS_SOURCES_20261213.csv"
SOURCE_SHA = "dd977493fc30c7b24bbeff3dbdd3b17218a7f6b9c7a8b8f6841eb74ddc780594"
RECHECK = (
    ROOT / "docs/analysis/six-month/CITY_SHENZHEN_CONTRACT_RECHECK_SOURCES_20261213.csv"
)
RECHECK_SHA = "8629e7cda1641a95401c25c5f046d7495e21ab93e0348659e483d6fcb33982a6"
PARENT = OUTPUT_ROOT / "city-liquidity-winter-20261213-v1.json"
PARENT_SHA = "66eb1956d5d3b3c9d2a40bd587a1704562b6f4940f7c40a2da1cc4e9e1d1a0f4"
MODES = (
    "both",
    "pressure",
    "volume",
    "stock",
    "matched",
    "direct",
    "fresh",
    "rechecked",
)


def corroborate(records: dict, rows: list[dict]) -> dict:
    merged = records.copy()
    for r in rows:
        month = date.fromisoformat(r["observation_month"] + "-01")
        if not (
            add_months(month, 1)
            <= date.fromisoformat(r["public_by_day"])
            <= date.fromisoformat(r["checked_on"])
            and r["verification"] == "direct"
            and re.fullmatch("[0-9a-f]{64}", r["sha256"])
            and any(
                v["verification"] == "indexed" and v["units"] == r["units"]
                for v in records[month]
            )
        ):
            raise ValueError("unmatched contract bulletin")
        merged[month] = [*merged[month], r]
    return merged


def listings() -> list[dict]:
    rows = list(csv.DictReader(_verified(SOURCE, SOURCE_SHA).decode().splitlines()))
    for r in rows:
        day, pub, checked = [
            date.fromisoformat(r[k]) for k in ("day", "public_by_day", "checked_on")
        ]
        if not (
            day <= pub <= checked
            and str(checked) == "2026-12-13"
            and int(r["units"]) > 0
            and r["verification"] in ("direct", "indexed")
            and re.fullmatch(
                "[0-9a-f]{64}" if r["verification"] == "direct" else "", r["sha256"]
            )
        ):
            raise ValueError("invalid listing source")
    return rows


def snapshot(rows: list[dict], at: date, direct: bool = False) -> dict | None:
    visible = [
        r
        for r in rows
        if r["public_by_day"] < str(at)
        and (not direct or r["verification"] == "direct")
        and 0 < (at - date.fromisoformat(r["day"])).days <= 21
    ]
    if not visible:
        return None
    day = max(r["day"] for r in visible)
    values = [int(r["units"]) for r in visible if r["day"] == day]
    return {
        "day": day,
        "age": (at - date.fromisoformat(day)).days,
        "low": min(values),
        "high": max(values),
    }


def indicators(old: dict | None, new: dict | None, q: dict | None) -> dict:
    covered = old is not None and new is not None
    stock = bool(old and new and new["high"] < old["low"])
    volume = bool(q and q["normalized"])
    pressure = False
    if old and new and q:
        a, b = q["before"], q["after"]
        pressure = b[0] * a[2] * old["low"] > a[1] * b[2] * new["high"]
    return {
        "both": volume and stock,
        "volume": volume,
        "stock": stock,
        "matched": volume and covered,
        "pressure": pressure,
        "fresh": bool(
            stock and volume and old and new and max(old["age"], new["age"]) <= 7
        ),
    }


def study(rows: list[dict], records: dict, extended: dict, t: str) -> dict:
    today = date.fromisoformat(t)
    earlier = add_months(today, -3)
    old, new = snapshot(rows, earlier), snapshot(rows, today)
    q = growth(records, t)
    votes = indicators(old, new, q)
    a, b = snapshot(rows, earlier, True), snapshot(rows, today, True)
    for key, source in (("direct", records), ("rechecked", extended)):
        votes[key] = indicators(a, b, growth(source, t, True))["both"]
    return {"old": old, "new": new, "quantity": q, "votes": votes}


def decide(f: dict, c: dict, info: dict | None) -> dict:
    prior = c["forecast_pct"]
    x, n = f["B"], prior["N"]
    if x != prior["X"] or any(prior[k] != f[k] for k in "UQTDZ"):
        raise ValueError("changed base forecast")
    eligible = c["eligible"]
    if eligible and not (x == n == f["Z"] == f["D"] and n < 0):
        raise ValueError("invalid consensus")
    votes = info["votes"] if info and eligible else {}
    row = forecast(
        f,
        (
            x != n or votes.get("both", False),
            x != n or votes.get("pressure", False),
            x != n,
        ),
        inventory=info,
        eligible=eligible,
    )
    if row["forecast_pct"]["N"] != n:
        raise ValueError("changed N")
    return row


def effect(ws: list[dict], key: str) -> dict:
    calls = []
    blocks: list[int] = []
    errors = []
    last = None
    for i, w in enumerate(ws):
        c = w["cities"]["深圳"]
        if not c["eligible"] or not c["inventory"]["votes"][key]:
            continue
        n, y = c["forecast_pct"]["N"], c["observed_pct"]
        errors.append(abs(y + n / 2) - abs(y - n))
        calls.append([w["origin"], c["observed_sign"]])
        if last is None or i - last >= 6:
            blocks.append(0)
        blocks[-1] += c["observed_sign"]
        last = i
    return {
        "changes": calls,
        "gained": sum(v > 0 for _, v in calls),
        "lost": sum(v < 0 for _, v in calls),
        "net": sum(blocks),
        "mae_delta_pp": fsum(errors) / len(ws),
        "drop_best": sum(blocks) - max([0] + blocks),
    }


def focus(ws: list[dict]) -> dict:
    group = ws[-34:]
    if group[0]["origin"] != "2023-07-12" or group[-1]["origin"] != "2026-04-12":
        raise ValueError("unexpected evaluation dates")
    local = {
        period: {mode: effect(g, mode) for mode in MODES}
        for period, g in (
            ("all", group),
            ("early", group[:18]),
            ("before_rally", group[:-5]),
        )
    }
    return {**overview(ws), "listings": local}


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    rows = listings()
    records = observations()["深圳"]
    extended = corroborate(
        records,
        list(csv.DictReader(_verified(RECHECK, RECHECK_SHA).decode().splitlines())),
    )
    prior = {
        (w["origin"], w["issued_on"], w["reference_month"], k): c
        for view in parent["publication_proxy"].values()
        for group in view.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= rows[0]["checked_on"]:
            raise ValueError("review acquisition day")
        return {
            k: decide(
                c["forecast_pct"],
                prior.pop((t, issued, m, k)),
                study(rows, records, extended, t)
                if k == "深圳" and t >= "2023-07-12"
                else None,
            )
            for k, c in w["cities"].items()
        }

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_shenzhen_listings", rule, focus)
    if prior:
        raise ValueError("unmatched previous forecasts")
    events(result)
    for field in ("inputs", "code_sha256"):
        result[field].update(parent[field])
    result["inputs"][PARENT.name] = PARENT_SHA
    result["code_sha256"][SOURCE.relative_to(ROOT).as_posix()] = SOURCE_SHA
    result["code_sha256"][RECHECK.relative_to(ROOT).as_posix()] = RECHECK_SHA
    for file in ("run_city_contract_transfer", "run_city_contract_check"):
        path = f"scripts/analysis/{file}.py"
        result["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    result["listings_checked_on"] = rows[0]["checked_on"]
    for field in (
        "deposit_available_at",
        "saving_first_available_at",
        "inventory_available_at",
        "credit_first_available_day",
    ):
        result[field] = parent[field]
    for stage, g in result["joint"].items():
        result["checks"][stage + "_outside_two"] = g["focus"]["outside_two"]["net"] > 0
        local = g["focus"]["listings"]
        for period, stats in local.items():
            b = stats["both"]
            result["checks"][stage + "_" + period + "_local"] = (
                b["net"] > max(0, stats["matched"]["net"]) and b["mae_delta_pp"] <= 0
            )
        result["checks"][stage + "_robust"] = (
            local["all"]["both"]["drop_best"] > 0
            and local["all"]["direct"]["net"] > 0
            and local["all"]["rechecked"]["net"] > 0
        )
    return gates(result)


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
