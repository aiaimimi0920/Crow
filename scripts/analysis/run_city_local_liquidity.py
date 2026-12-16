"""Check local balance-sheet acceleration when all price forecasts point down."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from fractions import Fraction
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_local_deposits import PROTOCOL, PROTOCOL_SHA
from .city_reversal_metrics import paired
from .run_city_funds_downside import summarize
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-mature-disagreement-20261213-v1.json"
PARENT_SHA = "560760cf278ee14e2aebd4d7adbe34c767e7750641747061fc773d33620adab0"
SOURCE = OUTPUT_ROOT / "city-local-deposits-20261213-v1.json"
SOURCE_SHA = "7a868826235dfbc66267dd992fc38ef9d336418accabbd5e3c2559b51f4ca09e"
CUTS = {"北京": ("2023-01", "2025-01", "2026-01"), "厦门": ("2023-01",)}


def accelerating(rows: list[dict], field: str, ratio: bool) -> bool:
    def limit(r: dict, delta: int) -> Fraction:
        return Fraction(2 * r[field] + delta, 2 * r["saving"] - delta if ratio else 2)

    a, b, c = rows
    now, middle, old = limit(c, -1), limit(b, 1), limit(a, -1)
    return now > middle and now + old > 2 * middle


def clock(data: dict, city: str, origin: str, issued: str) -> dict:
    visible = {m: r for m, r in data.items() if r["public_by_day"] < issued}
    end = max(visible, default=None)

    def missing(reason: str) -> dict:
        return {"end": end, "state": reason}

    if not end or end < str(add_months(date.fromisoformat(origin), -2))[:7]:
        return missing("stale")
    if end >= origin[:7]:
        raise ValueError("premature local release")
    months = [
        str(add_months(date.fromisoformat(end + "-01"), j))[:7] for j in range(-6, 1)
    ]
    if any(months[0] < cut <= end for cut in CUTS[city]):
        return missing("scope")
    if not all(m in visible for m in months):
        return missing("gap")
    points = [visible[m] for m in months[::3]]
    return {
        "end": end,
        "state": "usable",
        "last_day": max(visible[m]["public_by_day"] for m in months),
        "loan": accelerating(points, "loan", False),
        "ratio": points[2]["loan"] - points[1]["loan"] > 1
        and accelerating(points, "loan", True),
        "demand": accelerating(points, "demand", True) if city == "北京" else None,
    }


def decide(f: dict, prior: dict, signal: dict | None) -> dict:
    old = prior["forecast_pct"]
    x, n = f["B"], old["N"]
    if x != old["X"] or any(f[j] != old[j] for j in "UQTDZ"):
        raise ValueError("changed price history")
    eligible = prior["pattern"] == "--------"
    active = eligible and signal is not None and signal["state"] == "usable"
    if eligible and not (n == x == f["Z"] == f["D"] and direction(x) < 0):
        raise ValueError("inconsistent consensus")
    ratio = active and bool(signal and signal["ratio"])
    loan = active and bool(signal and signal["loan"])
    demand = active and bool(signal and signal["demand"])
    prior_change = x != n
    result = forecast(
        f,
        (prior_change or ratio, prior_change or loan, prior_change),
        signal=signal,
        eligible=eligible,
        demand_pct=-n / 2 if demand else n,
        combined_pct=-n / 2 if demand and ratio else n,
    )
    if result["forecast_pct"]["N"] != n:
        raise ValueError("changed N")
    return result


def detail(ws: list[dict], city: str) -> dict:
    rows = [w["cities"][city] for w in ws]
    out = {}
    for k in ("B", "M", "demand", "combined") if city == "北京" else ("B", "M"):
        scored = []
        calls = []
        for w, c in zip(ws, rows, strict=True):
            f = c["forecast_pct"]
            pred = f[k] if k in f else c[k + "_pct"]
            scored.append(
                {
                    **c,
                    "forecast_pct": {**f, "test": pred},
                    "forecast_sign": {**c["forecast_sign"], "test": direction(pred)},
                }
            )
            if pred != f["N"]:
                calls.append((w["origin"], c["signal"]["end"], c["observed_sign"]))
        out[k] = {**paired(scored, "test", "N"), "calls": calls}
    return {
        "n": len(rows),
        "availability": dict(Counter(c["signal"]["state"] for c in rows)),
        "eligible": sum(c["eligible"] for c in rows),
        "missed": dict(
            Counter(
                c["signal"]["state"]
                for c in rows
                if c["eligible"] and c["observed_sign"] == 1
            )
        ),
        "changes": out,
    }


def focus(ws: list[dict]) -> dict:
    return {
        **summarize(ws),
        "outside_two": paired(
            [
                c
                for w in ws
                if w["origin"][:4] not in ("2014", "2021")
                for c in w["cities"].values()
            ],
            "B",
            "N",
        ),
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    source = json.loads(_verified(SOURCE, SOURCE_SHA))
    if source["protocol_sha256"] != PROTOCOL_SHA:
        raise ValueError("changed source protocol")
    for doc in (parent, source):
        for file, h in doc["code_sha256"].items():
            _verified(ROOT / file, h)
        for file, h in doc["inputs"].items():
            _verified(OUTPUT_ROOT / file, h)
    accounts = {
        k: {r["observation_month"]: r for r in data}
        for k, data in source["sources"].items()
    }
    old = {
        (w["origin"], w["issued_on"], w["reference_month"], k): c
        for view in parent["publication_proxy"].values()
        for group in view.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= source["input_available_at"][:10]:
            raise ValueError("review acquisition day")
        return {
            k: decide(
                c["forecast_pct"],
                old.pop((t, issued, m, k)),
                clock(accounts[k], k, t, issued) if k in accounts else None,
            )
            for k, c in w["cities"].items()
        }

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_local_liquidity", rule, focus)
    if old:
        raise ValueError("unused previous forecasts")
    events(result)
    for doc, file, h in ((parent, PARENT, PARENT_SHA), (source, SOURCE, SOURCE_SHA)):
        for field in ("inputs", "code_sha256"):
            result[field].update(doc[field])
        result["inputs"][file.name] = h
    result["deposit_available_at"] = source["input_available_at"]
    for field in (
        "saving_first_available_at",
        "inventory_available_at",
        "credit_first_available_day",
    ):
        result[field] = parent[field]
    for stage, g in result["joint"].items():
        result["checks"][stage + "_outside_two"] = g["focus"]["outside_two"]["net"] > 0
        local = {}
        for city, name in (("北京", "primary"), ("厦门", "external")):
            ws = result["publication_proxy"][name][stage]["windows"]
            local[city] = {
                label: detail(group, city)
                for label, group in (
                    ("all", ws),
                    ("recent", ws[-70:]),
                    ("earlier", [w for w in ws if w["origin"] < "2025-12-01"]),
                )
            }
            b = local[city]["all"]["changes"]["B"]
            result["checks"][stage + "_" + name + "_local"] = (
                b["net"] >= int(stage == "initial") and b["mae_delta_pp"] <= 0
            )
        g["focus"]["local"] = local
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
