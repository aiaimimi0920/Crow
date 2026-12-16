"""Align local household credit flows with two complete contract quarters."""

from __future__ import annotations

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .run_city_contract_transfer import days
from .run_city_local_liquidity import CUTS


def volume(records: dict, months: list[date], at: str, direct: bool) -> list | None:
    quarters = []
    for start in (1, 4):
        quarter = months[start : start + 3]
        units = [
            [
                int(r["units"])
                for r in records.get(m, ())
                if r["public_by_day"] < at
                and (not direct or r.get("verification") != "indexed")
            ]
            for m in quarter
        ]
        if not all(units):
            return None
        quarters.append(
            [
                sum(map(min, units)),
                sum(map(max, units)),
                sum(days(m, at) for m in quarter),
            ]
        )
    return quarters


def weights(months: list[str], start: int, cumulative: bool) -> Counter[int]:
    result = Counter({start: -1, start + 3: 1})
    if cumulative:
        for i in range(start, start + 3):
            if months[i].endswith("-12"):
                result[i] += 1
    return result


def credit(records: dict, city: str, months: list[str], at: str) -> dict:
    if any(months[0] < cut <= months[-1] for cut in CUTS.get(city, ())):
        return {"state": "scope"}
    ytd = city == "深圳"
    a, b = [weights(months, j, ytd) for j in (0, 3)]
    visible = {
        i: records[m]
        for i, m in enumerate(months)
        if m in records
        and records[m]["public_by_day"] < at
        and (not ytd or records[m]["state"] == "usable")
    }
    if not (a.keys() | b.keys()) <= visible.keys():
        return {"state": "gap"}

    def bounds(w: Counter[int]) -> list[int]:
        value = 2 * sum(visible[i]["loan"] * v for i, v in w.items())
        radius = sum(map(abs, w.values()))
        return [value - radius, value + radius]

    # Bounds are in half ticks (0.005 亿元). The shared middle observation
    # simultaneously maximizes the first flow and minimizes the second.
    before, after = bounds(a), bounds(b)
    return {
        "state": "usable",
        "complete": len(visible) == 7,
        "before": before,
        "after": after,
        "last_day": max(visible[i]["public_by_day"] for i in a.keys() | b.keys()),
    }


def flags(v: list | None, loan: dict) -> dict:
    if not v:
        return {"volume": False, "paired": False}
    old, new = v
    rising = new[0] * old[2] > old[1] * new[2]
    if loan["state"] != "usable":
        return {"volume": rising, "paired": False}
    left, right = loan["before"], loan["after"]
    strong = left[0] > 0 and right[0] * old[0] > left[1] * new[1]
    return {
        "paired": True,
        "volume": rising,
        "finance": strong,
        "M": rising,
        "B": rising and strong,
        "complete": rising and strong and loan["complete"],
        "total": rising and right[0] > max(0, left[1]),
    }


def evidence(city: str, origin: str, issued: str, contracts: dict, loans: dict) -> dict:
    first = date.fromisoformat(origin).replace(day=1)
    if issued < origin or issued[:7] != origin[:7]:
        raise ValueError("unexpected issue date")
    months = [add_months(first, j) for j in range(-8, -1)]
    keys = [str(m)[:7] for m in months]
    v = volume(contracts, months, issued, False)
    direct = volume(contracts, months, issued, True)
    loan = credit(loans, city, keys, issued)
    votes = flags(v, loan)
    votes["direct"] = flags(direct, loan).get("B", False)
    return {"end": keys[-1], "units": v, "loan": loan, "votes": votes}
