"""Compare quarterly household flows without treating Shenzhen YTD changes as stocks."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from hashlib import sha256
from math import fsum

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_shenzhen_cashflow import PROTOCOL, PROTOCOL_SHA
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_liquidity import CUTS, SOURCE, SOURCE_SHA
from .run_city_local_liquidity import focus as overview
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-liquidity-winter-20261213-v1.json"
PARENT_SHA = "66eb1956d5d3b3c9d2a40bd587a1704562b6f4940f7c40a2da1cc4e9e1d1a0f4"
SZ = OUTPUT_ROOT / "city-shenzhen-cashflow-20261213-v1.json"
SZ_SHA = "2098cd2b27d6ca57a0fae4c2a81fc1031e8641d4243a386fc46eded390707c4e"
CITIES = ("北京", "厦门", "深圳")


def contrast(
    points: list[dict], field: str, ytd: bool, change: bool
) -> tuple[int, int]:
    # Express both quarters against the same starting balance. A repeated
    # year-end term has one error interval, not two independent ones.
    weights: Counter[int] = Counter()
    for pos, weight in zip(
        (0, 3, 6), (1, -2, 1) if change else (0, -1, 1), strict=True
    ):
        weights[pos] += weight
        if ytd:
            for j in range(pos):
                if points[j]["observation_month"].endswith("-12"):
                    weights[j] += weight
    return sum(coef * points[j][field] for j, coef in weights.items()), sum(
        map(abs, weights.values())
    )


def signal(data: dict, city: str, origin: str, issued: str) -> dict | None:
    visible = {
        m: r for m, r in data.items() if m >= "2023-01" and r["public_by_day"] < issued
    }
    if not visible:
        return None
    end = max(visible)
    if end >= origin[:7]:
        raise ValueError("premature report")
    if end < str(add_months(date.fromisoformat(origin), -2))[:7]:
        return None
    months = [
        str(add_months(date.fromisoformat(end + "-01"), i))[:7] for i in range(-6, 1)
    ]
    if any(months[0] < cut <= end for cut in CUTS.get(city, ())):
        return None
    if any(
        m not in visible or (city == "深圳" and visible[m]["state"] != "usable")
        for m in months
    ):
        return None
    points = [visible[m] for m in months]
    inc = contrast(points, "loan", city == "深圳", False)
    loan = contrast(points, "loan", city == "深圳", True)
    saving = contrast(points, "saving", city == "深圳", True)
    credit = 2 * inc[0] > inc[1] and 2 * loan[0] > loan[1]
    return {
        "end": end,
        "origin": origin,
        "issued": issued,
        "inc": inc,
        "loan": loan,
        "saving": saving,
        "credit": credit,
        "yes": credit and -2 * saving[0] > saving[1],
    }


def vote(c: dict, mode: str) -> bool:
    if mode == "prior":
        return c["prior"]
    if not c["eligible"] or (mode != "raw" and not c["regime"]):
        return False
    s = c["current" if mode == "now" else "delayed"]
    return bool(s and s["credit" if mode == "credit" else "yes"])


def decide(f: dict, c: dict, now: dict | None, past: dict | None) -> dict:
    x = f["B"]
    old = c["forecast_pct"]
    n = old["N"]
    if old["X"] != x or any(old[k] != f[k] for k in "UQTDZ"):
        raise ValueError("prior forecast mismatch")
    info = {
        "eligible": c["eligible"],
        "regime": c["weak"] and c["market"],
        "current": now,
        "delayed": past,
        "prior": old["B"] != n,
    }
    result = forecast(
        f, (x != n or vote(info, "both"), x != n or vote(info, "raw"), x != n), **info
    )
    if result["forecast_pct"]["N"] != n:
        raise ValueError("changed N")
    return result


def effect(ws: list[dict], k: str, mode: str, shared: bool) -> dict:
    usable = 0
    calls = []
    groups: list[list[int]] = []
    errors = []
    last = None
    for i, w in enumerate(ws):
        cells = w["cities"]
        c = cells[k]
        if shared and any(cells[a]["delayed"] is None for a in CITIES):
            continue
        s = c["current" if mode == "now" else "delayed"]
        if s:
            usable += 1
        if not vote(c, mode):
            continue
        n, y = c["forecast_pct"]["N"], c["observed_pct"]
        errors.append(abs(y + n / 2) - abs(y - n))
        calls.append((w["origin"], c["observed_sign"]))
        if last is None or i - last >= 6:
            groups.append([])
        groups[-1].append(c["observed_sign"])
        last = i
    net = sum(v for _, v in calls)
    result = {
        "changes": calls,
        "gained": sum(v > 0 for _, v in calls),
        "lost": sum(v < 0 for _, v in calls),
        "net": net,
        "drop_best": net - max([0] + [sum(g) for g in groups]),
        "mae_delta_pp": fsum(errors) / len(ws),
    }
    if mode != "prior":
        result["usable"] = usable
    return result


def focus(ws: list[dict]) -> dict:
    local = {}
    for k in CITIES:
        local[k] = {
            period: {
                mode: effect(group, k, mode, period == "shared")
                for mode in ("both", "raw", "credit", "now", "prior")
            }
            for period, group in (("all", ws), ("earlier", ws[:-5]), ("shared", ws))
        }
    return {
        **overview(ws),
        "flows": local,
        "overlap": [
            {
                "t": w["origin"],
                "signal": w["cities"]["深圳"]["delayed"],
                "gain": w["cities"]["深圳"]["observed_sign"]
                if vote(w["cities"]["深圳"], "both")
                else 0,
            }
            for w in ws
            if w["cities"]["北京"]["prior"]
        ],
    }


def build() -> dict:
    sources = ((PARENT, PARENT_SHA), (SOURCE, SOURCE_SHA), (SZ, SZ_SHA))
    docs = [json.loads(_verified(path, h)) for path, h in sources]
    parent, prior, sz = docs
    if sz["protocol_sha256"] != PROTOCOL_SHA:
        raise ValueError("changed protocol")
    for doc in docs:
        for file, h in doc["code_sha256"].items():
            _verified(ROOT / file, h)
        for file, h in doc.get("inputs", {}).items():
            _verified(OUTPUT_ROOT / file, h)
    accounts = {
        k: {r["observation_month"]: r for r in v}
        for k, v in {**prior["sources"], "深圳": sz["sources"]}.items()
    }
    old = {}
    for view in parent["publication_proxy"].values():
        for group in view.values():
            history: dict[tuple[str, str], dict | None] = {}
            for w in group["windows"]:
                t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
                if (
                    issued
                    >= min(prior["input_available_at"], sz["input_available_at"])[:10]
                ):
                    raise ValueError("review acquisition day")
                for k, c in w["cities"].items():
                    now = signal(accounts[k], k, t, issued) if k in accounts else None
                    past = history.get((k, str(add_months(date.fromisoformat(t), -3))))
                    if past and past["issued"] >= issued:
                        raise ValueError("non-historical signal")
                    old[t, issued, m, k] = c, now, past
                    history[k, t] = now

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        return {
            k: decide(
                c["forecast_pct"],
                *old.pop((w["origin"], w["issued_on"], w["reference_month"], k)),
            )
            for k, c in w["cities"].items()
        }

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_local_cashflow", rule, focus)
    if old:
        raise ValueError("unused histories")
    events(result)
    for (path, h), doc in zip(sources, docs, strict=True):
        for field in ("inputs", "code_sha256"):
            result[field].update(doc.get(field, {}))
        result["inputs"][path.name] = h
    result["shenzhen_available_at"] = sz["input_available_at"]
    for field in (
        "deposit_available_at",
        "saving_first_available_at",
        "inventory_available_at",
        "credit_first_available_day",
    ):
        result[field] = parent[field]
    for stage, g in result["joint"].items():
        result["checks"][stage + "_outside_two"] = g["focus"]["outside_two"]["net"] > 0
        for city, effects in g["focus"]["flows"].items():
            result["checks"][stage + "_" + city] = all(
                (b := effects[period]["both"])["drop_best"] > 0
                and b["net"] > 0
                and b["mae_delta_pp"] <= 0
                for period in ("all", "earlier")
            )
        result["checks"][stage + "_independent"] = (
            g["focus"]["flows"]["深圳"]["earlier"]["both"]["gained"] > 0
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
