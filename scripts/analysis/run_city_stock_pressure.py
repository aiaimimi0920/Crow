"""Compare changes in inventory run-off, daily sales and available area."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_rise_diagnostics import joint_summary
from .city_rolling import EPSILON_PP
from .city_stock_source import NAMES, load
from .city_turn_gate import score
from .run_city_cycle_stress import join
from .run_city_newhome_flow import base, focus, visible
from .run_city_peer_consensus import checked
from .run_city_regime import _verified
from .run_city_rise_allocation import pack
from .run_city_volume_chain import TABLE, TABLE_SHA
from .run_city_weekly_turnover import DOCS, SOURCE, SOURCE_SHA

PROTOCOL = DOCS / "CITY_STOCK_PRESSURE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "3fecbbd8aea99ea141c61994e35ee9ac8bddb668e6bb483006fe59286a874e87"
STOCK = DOCS / "CITY_STOCK_PRESSURE_SOURCES_20261213.csv"
STOCK_SHA = "18046c9cfde37b159f4ef6f1e343e734cdd337911d1e994842e13864a2c450eb"


def decide(f: dict, now: dict | None, old: dict | None, pace: int) -> dict:
    pct = {k: f[k] for k in "UQTDZ"}
    d = f["D"]
    pct.update(dict.fromkeys("BMNX", f["B"]))
    if now and old and d == f["Z"] == f["B"] and direction(d):
        shorter = (now["months_tenths"] - old["months_tenths"]) * d > 0
        more = (now["daily_tenths"] - old["daily_tenths"]) * d < 0
        less = (now["stock"] - old["stock"]) * d > 0
        slow = pace * d < 0
        for key, test in (("B", more and slow), ("M", less and slow), ("N", more)):
            if shorter and test:
                pct[key] = -d / 2
    return {
        "ranks": {},
        "now": now,
        "old": old,
        "pace": pace,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, w: dict, reports: dict) -> dict:
    t = date.fromisoformat(w["origin"])
    u = add_months(t, -3)
    if t.day != 12 or visible(reports, t, "taken"):
        raise ValueError("review actual clock")
    now = visible(reports, t, "public")
    old = visible(reports, u, "public")
    if not now or (
        old and reports[str(t)[:7]]["vendor"] != reports[str(u)[:7]]["vendor"]
    ):
        old = {}
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, i) for i in range(-5, 1)]
    cells = {}
    for k, c in w["cities"].items():
        pace = 0
        if now.get(k) and old.get(k):
            if any(str(cal[i][0]) > w["issued_on"] for i in months):
                raise ValueError("unpublished price")
            ticks = [round(cal[i][1][k] * 10) for i in months]
            pace = direction(prod(ticks[3:]) - prod(ticks[:3]))
        cells[k] = decide(c["forecast_pct"], now.get(k), old.get(k), pace)
    return {**{k: w[k] for k in DATES}, "cities": cells}


def faster(ws: list[dict]) -> dict:
    groups: dict[str, Counter] = {}
    for w in ws:
        for c in w["cities"].values():
            a, b = c["now"], c["old"]
            if a and b and a["months_tenths"] < b["months_tenths"]:
                sales = a["daily_tenths"] > b["daily_tenths"]
                supply = a["stock"] < b["stock"]
                key = (
                    ("both" if supply else "sales")
                    if sales
                    else ("supply" if supply else "neither")
                )
                groups.setdefault(key, Counter())[str(c["observed_sign"])] += 1
    return {k: dict(v) for k, v in groups.items()}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    meta, prices, prior, _ = base()
    data = load(
        _verified(SOURCE, SOURCE_SHA),
        _verified(TABLE, TABLE_SHA),
        _verified(STOCK, STOCK_SHA),
    )
    for module in (
        "run_city_stock_pressure",
        "city_stock_source",
        "city_volume_chain",
        "run_city_volume_chain",
    ):
        path = f"scripts/analysis/{module}.py"
        meta["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        for name, p in prior.items():
            ws = p[stage]["windows"]
            calls = [project(prices[name], w, data) for w in ws]
            rows = [score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)]
            proxy[name][stage] = pack(rows, p[stage])
        common = join(proxy, stage)
        joint[stage] = {
            **joint_summary(proxy, stage),
            "seven": focus(common, set(NAMES)),
            "faster": faster(common[-52:-4]),
        }
    results = checked(proxy, joint)
    for stage, h in joint.items():
        g = h["seven"]
        b, x = g["scores"]["B"], g["scores"]["X"]
        results[stage + "_seven"] = (
            b["hits"] >= x["hits"] + int(stage == "initial")
            and b["directional_n"] >= x["directional_n"]
            and b["mae_pp"] <= x["mae_pp"] + EPSILON_PP
            and all(g["by_truth"][s]["B-X"]["net"] >= 0 for s in ("-1", "1"))
        )
    g = joint["initial"]["seven"]
    results["seven_years"] = all(v["B-X"] > 0 for v in g["omit_year"].values())
    results["seven_blocks"] = all(
        v["B-X"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
    )
    return {
        **meta,
        "kind": "resale_stock_pressure_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "stock_sha256": STOCK_SHA,
        "chain_sha256": TABLE_SHA,
        "publication_proxy": proxy,
        "joint": joint,
        "checks": results,
        "passed": all(results.values()),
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
