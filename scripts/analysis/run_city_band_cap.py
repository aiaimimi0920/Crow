"""Cap any magnitude uplift at the current out-of-group median forecast."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from statistics import median

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction import direction
from .city_paired_bands import calendar
from .city_reversal_metrics import paired
from .run_city_band_scale import passes, rescale, robust, tails
from .run_city_down_scale import joint
from .run_city_paired_bands import SOURCE
from .run_city_regime import _verified
from .run_city_registered_gz import PRICE, summary

PARENT = OUTPUT_ROOT / "city-band-scale-20261213-v1.json"
PARENT_SHA = "93b317dccb3cf6b013389f7bbd87c5a08aa6b7913697c17b0c5cf0182f712217"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BAND_CAP_PROTOCOL_20261213.md"
PROTOCOL_SHA = "8b791062b1aea907e5b01b6846f4a3c27af72a66d9b71ef382c66ec41258b464"


def ceiling(calls: dict, groups: dict, group: str) -> float:
    return median(abs(n) for k, n in calls.items() if groups[k] != group)


def capped(previous: dict, limit: float) -> dict:
    n = previous["N"]

    def adjust(key: str, cap: float) -> float:
        if previous[key] == n or abs(n) >= cap:
            return n
        return direction(n) * min(abs(previous[key]), cap)

    pct = {
        "N": n,
        "I": previous["I"],
        "B": adjust("B", limit),
        "M": adjust("M", limit),
        "A": adjust("B", 1.0),
        "W": adjust("W", limit),
        "H": previous["B"],
    }
    signs = {k: direction(v) for k, v in pct.items()}
    if any(signs[k] != signs["N"] for k in "BMAWH"):
        raise ValueError("cap altered direction")
    return {
        "forecast_pct": pct,
        "forecast_sign": signs,
        "limit": limit,
        "roll": pct["B"] != n,
    }


def apply_caps(price: dict, cal: dict, stage: str) -> dict:
    panels = rescale(price, cal, stage)
    common = panels.pop("joint")
    groups = price["groups"]
    for i, batch in enumerate(common):
        calls = {k: c["forecast_pct"]["N"] for k, c in batch["cities"].items()}
        for name, ws in panels.items():
            w = ws[i - len(common)]
            if (w["issued_on"], w["origin"]) != (batch["issued_on"], batch["origin"]):
                raise ValueError("mismatched cap calendar")
            limit = ceiling(calls, groups, name)
            for k, c in w["cities"].items():
                w["cities"][k] = {**c, **capped(c["forecast_pct"], limit)}
    panels["joint"] = joint(panels, groups)
    return panels


def study(parent: dict, price: dict, cal: dict, stage: str) -> dict:
    panels = apply_caps(price, cal, stage)
    reports = {k: summary(ws) for k, ws in panels.items()}
    checks = {}
    for name, report in reports.items():
        ws = panels[name]
        periods = {
            "all": ws,
            "recent": ws[-70:],
            "census": ws[-55:],
            "weak_years": [w for w in ws if "2022" <= w["origin"][:4] <= "2025"],
            "press": [w for w in ws if "2018-03" <= w["origin"] < "2021-10"],
        }
        for period, row in report.items():
            row["scaled"] = row.pop("exit_count")
            prev = parent[stage]["reports"][name][period]["scores"]
            if row["scores"]["N"] != prev["N"] or row["scores"]["H"] != prev["B"]:
                raise ValueError("changed reference scores")
            cs = [c for w in periods[period] for c in w["cities"].values()]
            if len(cs) != row["n"]:
                raise ValueError("unequal tail samples")
            row["tails"] = tails(cs)
            row["avoided"] = paired(
                [
                    c
                    for c in cs
                    if not c["roll"]
                    and c["forecast_pct"]["H"] != c["forecast_pct"]["N"]
                ],
                "H",
                "N",
            )
            if name in ("primary", "external", "joint") and period != "press":
                checks[name + "_" + period] = passes(row, period in ("all", "census"))
    common = panels["joint"]
    g = reports["joint"]["all"]
    stable = robust(common)
    checks["events"] = (
        max(
            stable["drop_two"],
            stable["drop_year_window"],
            stable["prior"],
            stable["first"]["mae_delta_pp"] or 0,
        )
        < 0
    )
    checks["blocks"] = all(
        iv["B"]["mae_delta_pp"][1] < 0 for iv in g["intervals"].values()
    )
    checks["control"] = all(
        g["scores"]["B"]["mae_pp"] < g["scores"][q]["mae_pp"] for q in "MAWH"
    )
    actions = [
        {"origin": w["origin"], "city": k, **c}
        for w in common
        for k, c in w["cities"].items()
        if c["roll"]
    ]
    return {
        "reports": reports,
        "stability": stable,
        "actions": actions,
        "checks": checks,
        "passed": all(checks.values()),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**parent["code_sha256"], **parent["sources"]}.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)

    def read(name: str) -> dict:
        return json.loads(_verified(OUTPUT_ROOT / name, parent["inputs"][name]))

    price = read(PRICE)
    cal = calendar(parent["inputs"], read(SOURCE.name))
    results = {s: study(parent, price, cal, s) for s in ("initial", "revision")}
    first, second = [
        {(c["month"], c["city"]) for c in r["actions"]} for r in results.values()
    ]
    file = "scripts/analysis/run_city_band_cap.py"
    return {
        **parent,
        "kind": "city_band_cap_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        **results,
        "same_quote": len(first & second),
        "passed": all(x["passed"] for x in results.values()),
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
