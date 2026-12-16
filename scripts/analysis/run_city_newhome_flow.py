"""Test new-home transaction flows on the existing resale direction forecasts."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_newhome_source import TARGETS, load
from .city_paired_study import summarize
from .city_rise_diagnostics import joint_summary
from .city_rolling import EPSILON_PP
from .city_turn_gate import score
from .city_weekly_turnover import CITIES
from .run_city_cycle_stress import join
from .run_city_peer_consensus import checked
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack
from .run_city_weekly_turnover import DOCS, SOURCE, SOURCE_SHA

PROTOCOL = DOCS / "CITY_NEWHOME_FLOW_PROTOCOL_20261213.md"
PROTOCOL_SHA = "35cbd7c6d12856059e2d12e9c4480ba4805952335ef56263519e5a1c616641ae"
LEDGER = OUTPUT_ROOT / "city-peer-transition-20261213-v1.json"
LEDGER_SHA = "bded0b1418baf4125372fe8eb671e5d03801f22f71d20998b45aa3f5aefea0fa"
NEW = DOCS / "CITY_NEWHOME_FLOW_SOURCES_20261213.csv"
NEW_SHA = "e053450fbbd7fb16b40a3ca94e92da12b56aede492c2512036854bd30d9233b6"


def decide(c: dict, now: dict | None, old: dict | None, ticks: list[int]) -> dict:
    f = c["forecast_pct"]
    pct = {k: f[k] for k in "UQTDZ"}
    d = pct["D"]
    pct.update(dict.fromkeys("BMNX", f["B"]))
    if now and old and d == f["Z"] == f["B"] and direction(d):
        if len(ticks) != 12:
            raise ValueError("incomplete resale history")
        price = d * (prod(ticks[-3:]) - 1000**3) > 0
        faster = d * (prod(ticks[-6:]) - prod(ticks[:6])) > 0
        for key, metric in (("B", "week"), ("M", "month"), ("N", "week")):
            a, b = now[metric], old[metric]
            opposed = a * d < 0 and b * d < 0 and now["year"] * d > 0
            strong = abs(a) + abs(b) > 2 * abs(now["year"])
            if price and opposed and (key == "N" or (faster and strong)):
                pct[key] = -d / 2
    return {
        "ranks": {},
        "now": now,
        "old": old,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def visible(reports: dict, t: date, clock: str) -> dict:
    entry = reports.get(str(t)[:7])
    if not entry or entry[clock] >= str(t):
        return {}
    return entry["cities"]


def project(cal: Calendar, w: dict, reports: dict) -> dict:
    t = date.fromisoformat(w["origin"])
    now = visible(reports, t, "public")
    old = visible(reports, add_months(t, -1), "public")
    if t.day != 12 or visible(reports, t, "taken"):
        raise ValueError("review actual retrieval clock")
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, i) for i in range(-11, 1)]
    cells = {}
    for k, c in w["cities"].items():
        ticks = []
        if now.get(k) and old.get(k):
            if any(str(cal[i][0]) > w["issued_on"] for i in months):
                raise ValueError("late resale price")
            ticks = [round(cal[i][1][k] * 10) for i in months]
        cells[k] = decide(c, now.get(k), old.get(k), ticks)
    return {**{k: w[k] for k in DATES}, "cities": cells}


def focus(ws: list[dict], cities: set[str]) -> dict:
    rows = [
        {
            "origin": w["origin"],
            "cities": {k: c for k, c in w["cities"].items() if k in cities},
        }
        for w in ws
        if "2022-01" <= w["origin"][:7] <= "2025-12"
    ]
    if len(rows) != 48 or rows[0]["cities"].keys() != cities:
        raise ValueError("incorrect new-home panel")
    g = summarize(rows, ("B-X", "M-X", "N-X", "X-Z"))
    cs = [c for w in rows for c in w["cities"].values()]
    return {
        **g,
        "available": sum(bool(c["now"]) for c in cs),
        "both": sum(bool(c["now"] and c["old"]) for c in cs),
    }


def gates(proxy: dict, joint: dict) -> dict:
    out = checked(proxy, joint)
    for stage, v in joint.items():
        for name in ("target", "additional"):
            g = v[name]
            b, x = g["scores"]["B"], g["scores"]["X"]
            out[stage + "_" + name] = (
                b["hits"] >= x["hits"] + int(stage == "initial")
                and b["directional_n"] >= x["directional_n"]
                and b["mae_pp"] <= x["mae_pp"] + EPSILON_PP
                and all(g["by_truth"][s]["B-X"]["net"] >= 0 for s in ("-1", "1"))
            )
    g = joint["initial"]["target"]
    out["target_years"] = all(v["B-X"] > 0 for v in g["omit_year"].values())
    out["target_blocks"] = all(
        v["B-X"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
    )
    return out


def base() -> tuple[dict, dict, dict, dict]:
    parent = json.loads(_verified(LEDGER, LEDGER_SHA))
    meta, _, prices, _ = inputs()
    if any(
        meta[k] != parent[k] for k in ("first_retrieval", "retrieval", "source_sha256")
    ):
        raise ValueError("changed clock")
    for path, h in parent["code_sha256"].items():
        _verified(ROOT / path, h)
    for path, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / path, h)
    meta["inputs"] = {**parent["inputs"], LEDGER.name: LEDGER_SHA}
    code = parent["code_sha256"].copy()
    for module in ("run_city_newhome_flow", "city_newhome_source"):
        path = f"scripts/analysis/{module}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    reports = load(_verified(SOURCE, SOURCE_SHA), _verified(NEW, NEW_SHA))
    meta.update(code_sha256=code, newhome_sha256=NEW_SHA)
    return meta, prices, parent["publication_proxy"], reports


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    meta, prices, prior, reports = base()
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        for name, p in prior.items():
            ws = p[stage]["windows"]
            calls = [project(prices[name], w, reports) for w in ws]
            rows = [score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)]
            proxy[name][stage] = pack(rows, p[stage])
        common = join(proxy, stage)
        joint[stage] = {
            **joint_summary(proxy, stage),
            "target": focus(common, set(TARGETS)),
            "additional": focus(common, set(TARGETS) - set(CITIES)),
        }
    results = gates(proxy, joint)
    return {
        **meta,
        "kind": "resale_newhome_flow_v1",
        "protocol_sha256": PROTOCOL_SHA,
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
