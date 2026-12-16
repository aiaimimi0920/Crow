"""Separate strong reversal margins from sign-preserving path calibration."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from math import expm1

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_direction_metrics import hit
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_paired_study import summarize
from .city_reversal_metrics import paired
from .run_city_cycle_stress import join
from .run_city_monthly_projection import spaced
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PROJECTION_MARGIN_PROTOCOL_20261213.md"
PROTOCOL_SHA = "e2005f28ffb0ce75a60e677794dd9eebbf7126448d16c49a82cdb8ef57fe5a96"
PARENT = OUTPUT_ROOT / "city-monthly-projection-20261213-v1.json"
PARENT_SHA = "46e4685b0ce75aae6fe9179d3ab52b27547b883068dacdfb53ff6422e670e069"


def decide(f: dict, path: list[list[float]] | None) -> dict:
    x = f["B"]
    s = direction(x)
    if path is None or not s or x != f["Z"] or x != f["D"]:
        return forecast(f, (False, False, False), totals=None)
    totals = [100 * expm1(sum(row) / 100) for row in path]
    opposite = all(s * direction(v) < 0 for row in path for v in row)
    change = opposite and min(map(abs, totals)) > abs(x)
    blend = (x + sum(v for v in totals if direction(v) == s)) / 3
    if direction(blend) != s:
        raise ValueError("amplitude control changed direction")
    result = forecast(f, (change, False, change), totals=totals)
    result["forecast_pct"]["M"] = blend
    if not change:
        result["forecast_pct"]["B"] = blend
    return result


def magnitude(rows: list[dict]) -> dict:
    g = summarize(rows, ("M-X",))
    cs = [c for w in rows for c in w["cities"].values()]
    omitted = {}
    for year in g["omit_year"]:
        other = [
            c for w in rows if w["origin"][:4] != year for c in w["cities"].values()
        ]
        omitted[year] = paired(other, "M", "X")["mae_delta_pp"]
    return {
        "changes": g["pairs"]["M-X"],
        "truth": {s: g["by_truth"][s]["M-X"] for s in ("1", "-1")},
        "wrong": paired([c for c in cs if not hit(c, "X")], "M", "X"),
        "omit_year": omitted,
        "intervals": {k: r["M-X"]["mae_delta_pp"] for k, r in g["intervals"].items()},
    }


def focus(ws: list[dict]) -> dict:
    def subset(block: list[dict]) -> dict:
        cs = [c for w in block for c in w["cities"].values()]
        return {k: paired(cs, k, "X") for k in "BMN"}

    return {
        "weak_market": subset(ws[-52:-4]),
        "last_five": subset(ws[-5:]),
        "earlier": subset(ws[:-5]),
        "spaced": spaced(ws),
    }


def passes(g: dict, joint: bool) -> bool:
    return (
        g["changes"]["mae_delta_pp"] < 0
        and all(r["mae_delta_pp"] <= 0 for r in g["truth"].values())
        and (not joint or all(v[1] < 0 for v in g["intervals"].values()))
    )


def build() -> dict:
    source = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in source["code_sha256"].items():
        _verified(ROOT / file, h)
    paths = {}
    for group in source["publication_proxy"].values():
        for stage in ("initial", "revision"):
            for w in group[stage]["windows"]:
                for k, c in w["cities"].items():
                    paths[w["origin"], w["issued_on"], w["reference_month"], k] = c[
                        "projection"
                    ]

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        return {
            k: decide(
                c["forecast_pct"],
                paths[w["origin"], w["issued_on"], w["reference_month"], k],
            )
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_projection_margin", rule, focus)
    doc["code_sha256"].update(source["code_sha256"])
    doc["inputs"][PARENT.name] = PARENT_SHA
    checks = doc["checks"]
    group = doc["joint"]["initial"]["focus"]
    checks["before_last_five"] = group["earlier"]["B"]["net"] > 0
    checks["spaced"] = group["spaced"]["net"] > 0
    proxy = doc["publication_proxy"]
    audit = {}
    for stage in ("initial", "revision"):
        for name in ("primary", "external", "joint"):
            ws = (
                join(proxy, stage) if name == "joint" else proxy[name][stage]["windows"]
            )
            for period, block in (("all", ws), ("recent", ws[-70:])):
                g = magnitude(block)
                audit[f"{name}_{stage}_{period}"] = {
                    **g,
                    "passed": passes(g, name == "joint"),
                }
    return {
        **doc,
        "passed": all(checks.values()),
        "amplitude": audit,
        "amplitude_passed": all(g["passed"] for g in audit.values()),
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
