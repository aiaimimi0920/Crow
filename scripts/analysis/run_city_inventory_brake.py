"""Confirm slowdowns against inventory pressure, rotating distinct peer pools."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_buyer_funds import latest
from .run_city_dual_brake import decide as brake
from .run_city_dual_brake import slowdown
from .run_city_funds_downside import summarize
from .run_city_inventory_cover import SOURCE, SOURCE_SHA, gates
from .run_city_rebound_fade import GROUPS, histories
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_INVENTORY_BRAKE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "806877ec68bccca43b61b82c986dfd0d9a23d5d61f2ccd0f7046e83d1481ecf7"
PARENT = OUTPUT_ROOT / "city-inventory-cover-20261213-v1.json"
PARENT_SHA = "7e99154c97322c9f3fca94bd045ddc1ff663315eb0619ae73df3f7c8beaaeb34"
SLOW = OUTPUT_ROOT / "city-dual-brake-20261213-v1.json"
SLOW_SHA = "8d17b25f1ac11a007d52119960366f3156cd6dc4e95bb20aaa0a0af56a166d4d"


def pools(
    cal: Calendar, months: list[date], at: str, data: dict, prices: dict
) -> list[dict]:
    result: list[dict] = []
    for names in GROUPS:
        if months[0] < date(2013, 1, 1) or any(
            max(
                str(prices[name][m][0]),
                str(cal[m][0]),
                data[str(m)[:7]]["public_by_day"],
            )
            > at
            for name in names
            for m in months
        ):
            result.append({})
            continue
        result.append(
            {
                k: slowdown(prices[name], months, data, k)
                for name in names
                for k in prices[name][months[0]][1]
            }
        )
    return result


def decide(
    f: dict,
    old: dict,
    slow: dict,
    r: dict | None,
    votes: list[dict],
    local: int,
    last: int,
    k: str,
) -> dict:
    x = f["B"]
    if x != old["X"] or x != slow["X"]:
        raise ValueError("unmatched prior forecast")
    against = [brake(f, k, p, local, last)["forecast_pct"]["B"] for p in votes]
    if against[0] != slow["B"]:
        raise ValueError("changed dual-market trigger")
    stock = r["unsold_yoy_tenths"] if r else None
    gap = stock - r["residential_yoy_tenths"] if r and stock is not None else None
    amend = direction(x) > 0 and x == old["M"] and gap is not None and gap > 1
    extra = [amend and a != x for a in against]
    prior = old["M"] != x
    call = forecast(f, (prior or extra[0], prior, old["N"] != x), gap=gap, extra=extra)
    if any(call["forecast_pct"][j] != old[j] for j in "MN"):
        raise ValueError("changed inventory control")
    return call


def transfer(ws: list[dict], idx: int, donors: set[str]) -> dict:
    added = [
        (w["origin"], k, c)
        for w in ws
        for k, c in w["cities"].items()
        if c["extra"][idx]
    ]

    def effects(excluded: tuple[str, ...] = (), outside: bool = False) -> dict:
        picks = [
            -c["observed_sign"]
            for t, k, c in added
            if t[:4] not in excluded and (not outside or k not in donors)
        ]
        return {
            "n": len(picks),
            "gained": picks.count(1),
            "lost": picks.count(-1),
            "net": sum(picks),
        }

    return {
        "all": effects(),
        "outside": effects(outside=True),
        "without_2014": effects(("2014",)),
        "without_both": effects(("2014", "2021")),
        "months": sorted({t for t, _, _ in added}),
    }


def focus(ws: list[dict]) -> dict:
    results = {}
    for i, group in enumerate(GROUPS):
        donors = {
            k for name in group for k in histories()[name][min(histories()[name])][1]
        }
        results["+".join(group)] = transfer(ws, i, donors)
    return {
        **summarize(ws),
        "transfer": results,
        "added": paired([c for w in ws for c in w["cities"].values()], "B", "M"),
    }


def frozen(doc: dict) -> dict:
    return {
        (w["origin"], w["issued_on"], w["reference_month"], k): c["forecast_pct"]
        for p in doc["publication_proxy"].values()
        for group in p.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }


def build() -> dict:
    inputs = ((PARENT, PARENT_SHA), (SLOW, SLOW_SHA), (SOURCE, SOURCE_SHA))
    docs = [json.loads(_verified(path, h)) for path, h in inputs]
    for prior in docs:
        for file, h in prior["code_sha256"].items():
            _verified(ROOT / file, h)
        for file, h in prior["inputs"].items():
            _verified(OUTPUT_ROOT / file, h)
    parent, slow, source = docs
    old_calls = frozen(parent)
    old_brakes = frozen(slow)

    def rule(cal: Calendar, w: dict, data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= source["input_available_at"][:10]:
            raise ValueError("review acquisition clock")
        end = date.fromisoformat(m + "-01")
        months = [add_months(end, i) for i in range(-5, 1)]
        votes = pools(cal, months, issued, data, histories())
        r = latest(source["sources"], t, issued)
        out = {}
        for k, c in w["cities"].items():
            key = (t, issued, m, k)
            local = slowdown(cal, months, data, k) if any(votes) else 0
            out[k] = decide(
                c["forecast_pct"],
                old_calls[key],
                old_brakes[key],
                r,
                votes,
                local,
                direction(cal[end][1][k] - 100),
                k,
            )
        return out

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_inventory_brake", rule, focus)
    for (artifact, h), prior in zip(inputs, docs, strict=True):
        doc["code_sha256"].update(prior["code_sha256"])
        doc["inputs"][artifact.name] = h
    for mod in ("run_city_dual_brake", "run_city_rebound_fade"):
        path = f"scripts/analysis/{mod}.py"
        doc["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    doc["inventory_available_at"] = source["input_available_at"]
    for stage, g in doc["joint"].items():
        doc["checks"][stage + "_transfer"] = all(
            v["without_2014"]["net"] > 0 for v in g["focus"]["transfer"].values()
        )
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
