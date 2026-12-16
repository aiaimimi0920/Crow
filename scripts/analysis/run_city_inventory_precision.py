"""Audit rounded resale and new-home confirmation of two downside alerts."""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_credit import schedule, signal
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_buyer_funds import latest
from .run_city_credit import AS_OF, CREDIT, CREDIT_SHA
from .run_city_dual_brake import resale
from .run_city_funds_downside import summarize
from .run_city_funds_momentum import FIELDS, changes
from .run_city_inventory_brake import frozen
from .run_city_inventory_cover import PARENT as DOWN
from .run_city_inventory_cover import PARENT_SHA as DOWN_SHA
from .run_city_inventory_cover import SOURCE, SOURCE_SHA, gates
from .run_city_regime import _verified

PROTOCOL = (
    ROOT / "docs/analysis/six-month/CITY_INVENTORY_PRECISION_PROTOCOL_20261213.md"
)
PROTOCOL_SHA = "b85ee5209008148bcaaffe0f1e74f6ea2486a54fdd8ceed02cb77f6726e360e9"
PARENT = OUTPUT_ROOT / "city-inventory-credit-20261213-v1.json"
PARENT_SHA = "75e392fcb58549465ce69b808a3f3a9c36fca021b3f5626495d22f3ced52243f"
SHIFTS = (1, 0, -1)


def votes(ticks: list[int], delta: int) -> list[bool]:
    if len(ticks) != 6:
        raise ValueError("two complete quarters required")
    return [
        delta + s < 0
        and prod(2 * v + s for v in ticks[3:]) < prod(2 * v - s for v in ticks[:3])
        for s in SHIFTS
    ]


def ballot(cal: Calendar, months: list[date], data: dict, k: str) -> list[bool]:
    ticks = [round(cal[m][1][k] * 10) for m in months]
    curr, old = [data[str(m)[:7]]["ticks"][k][1] for m in (months[-1], months[-4])]
    return votes(ticks, curr - old)


def pool(cal: Calendar, months: list[date], data: dict, issued: str) -> dict:
    market = resale()
    if months[0] < date(2013, 1, 1) or any(
        max(str(market[m][0]), str(cal[m][0]), data[str(m)[:7]]["public_by_day"])
        > issued
        for m in months
    ):
        return {}
    cities = market[months[0]][1]
    if len(cities) != 16:
        raise ValueError("changed reference cities")
    return {k: ballot(market, months, data, k) for k in cities}


def decide(
    f: dict,
    old: dict,
    prior: dict,
    last: int,
    local: list[bool],
    peers: list[list[bool]],
    gap: int | None,
    falling: bool,
    credit: int,
) -> dict:
    x = f["B"]
    if old["X"] != x or prior["X"] != x or any(old[j] != f[j] for j in "UQTDZ"):
        raise ValueError("different baseline")
    fixed = prior["N"] != x
    eligible = direction(x) > 0 and x == f["Z"] == f["D"] and not fixed
    funds = eligible and falling and all(direction(f[k]) > 0 for k in "UQT")
    if (funds and last <= 1000) != (prior["M"] != x) or prior["B"] != old["N"]:
        raise ValueError("changed funding signal")
    veto = gap is not None and gap < -1 and credit == 1
    use_funds = funds and not veto
    stock = eligible and gap is not None and gap > 1
    counts = [sum(v[j] for v in peers) for j in range(3)]
    broad = [bool(peers) and 4 * n >= 3 * len(peers) for n in counts]
    flags = [
        fixed
        or (2 * last + s <= 2000 and (use_funds or (stock and local[i] and broad[i])))
        for i, s in enumerate(SHIFTS)
    ]
    b, n, m = flags
    if not b <= n <= m or old["B"] != (-x / 2 if n else x):
        raise ValueError("non-nested or changed alert")
    branch = (
        "fixed" if fixed else "funds" if use_funds and m else "brake" if m else None
    )
    reasons = []
    if m and not b:
        if last == 1000:
            reasons.append("flat")
        if not use_funds:
            if not local[0]:
                reasons.append("local")
            if not broad[0]:
                reasons.append("peers")
    return forecast(
        f,
        (b, m, n),
        branch=branch,
        reasons=reasons,
        counts=counts if stock and m else None,
    )


def focus(ws: list[dict]) -> dict:
    cells = [c for w in ws for c in w["cities"].values() if c["branch"]]
    result = {}
    for name in ("fixed", "funds", "brake"):
        group = [c for c in cells if c["branch"] == name]
        result[name] = {k: paired(group, k, "X") for k in "BNM"}
    for reason in ("flat", "local", "peers"):
        result[reason] = {}
        for label, active in (("removed", True), ("added", False)):
            group = [
                c
                for c in cells
                if reason in c["reasons"]
                and (c["forecast_pct"]["N"] != c["forecast_pct"]["X"]) == active
            ]
            result[reason][label] = paired(group, "M", "X")
    return {**summarize(ws), "sensitivity": result}


def build() -> dict:
    inputs = ((PARENT, PARENT_SHA), (DOWN, DOWN_SHA), (SOURCE, SOURCE_SHA))
    docs = [json.loads(_verified(path, h)) for path, h in inputs]
    for doc in docs:
        for file, h in doc["code_sha256"].items():
            _verified(ROOT / file, h)
        for file, h in doc["inputs"].items():
            _verified(OUTPUT_ROOT / file, h)
    parent, down, source = docs
    old, prior = frozen(parent), frozen(down)
    records = source["sources"]
    public = schedule(
        json.loads(_verified(CREDIT, CREDIT_SHA))["sources"], AS_OF, "publication_proxy"
    )

    def rule(cal: Calendar, w: dict, data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        end = date.fromisoformat(m + "-01")
        if str(cal[end][0]) > issued or issued >= min(
            parent["credit_first_available_day"], source["input_available_at"][:10]
        ):
            raise ValueError("changed input visibility")
        months = [add_months(end, j) for j in range(-5, 1)]
        group = pool(cal, months, data, issued)
        trend = changes(records, t, issued)
        falling = all(trend.get(k) == -1 for k in FIELDS)
        loan = signal(public, date.fromisoformat(issued) - timedelta(days=1))["sign"]
        r = latest(records, t, issued)
        gap = (
            None
            if r is None or r["unsold_yoy_tenths"] is None
            else r["unsold_yoy_tenths"] - r["residential_yoy_tenths"]
        )
        out = {}
        for k, c in w["cities"].items():
            key = (t, issued, m, k)
            local = ballot(cal, months, data, k) if group else [False] * 3
            others = [v for city, v in group.items() if city != k]
            out[k] = decide(
                c["forecast_pct"],
                old[key],
                prior[key],
                round(cal[end][1][k] * 10),
                local,
                others,
                gap,
                falling,
                loan,
            )
        return out

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_inventory_precision", rule, focus)
    for (artifact, h), ancestor in zip(inputs, docs, strict=True):
        doc["code_sha256"].update(ancestor["code_sha256"])
        doc["inputs"][artifact.name] = h
    doc["inputs"][CREDIT.name] = CREDIT_SHA
    doc["inventory_available_at"] = source["input_available_at"]
    doc["credit_first_available_day"] = parent["credit_first_available_day"]
    return gates(doc)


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
