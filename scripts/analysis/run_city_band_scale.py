"""Hold direction fixed and audit six-month magnitude on synchronous accelerations."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction import direction
from .city_direction_metrics import error
from .city_paired_bands import calendar
from .city_reversal_metrics import paired
from .run_city_band_pulse import evaluate
from .run_city_band_speed import project
from .run_city_down_scale import joint
from .run_city_paired_bands import SOURCE
from .run_city_regime import _verified
from .run_city_registered_gz import PRICE, summary

PARENT = OUTPUT_ROOT / "city-band-pulse-20261213-v1.json"
PARENT_SHA = "b4573d535480fa73699a4ceec7a77bbce1254770beefe07a7d787cee2e308bb0"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BAND_SCALE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "835154937aa1c50c416aa0a5044b5aa5904022ae243c1e6b44de3e068bf78875"


def scale(n: float, local: float, votes: dict) -> dict:
    s = direction(n)
    same = s != 0 and direction(local) == s
    active = same and votes["B"] * 2 > votes["outside"]
    total = same and votes["total"] * 2 > votes["outside"]
    pct = {
        "N": n,
        "I": local,
        "B": 1.5 * n if active else n,
        "M": 1.5 * n if same else n,
        "A": 2 * n if active else n,
        "W": 1.5 * n if total else n,
        "H": n / 2 if active else n,
    }
    signs = {k: direction(v) for k, v in pct.items()}
    if any(signs[k] != s for k in "BMAWH"):
        raise ValueError("amplitude altered direction")
    return {"forecast_pct": pct, "forecast_sign": signs, "flip": False, "roll": active}


def rescale(price: dict, cal: dict, stage: str) -> dict:
    panels = project(price, cal, stage)
    panels.pop("joint")
    pulse = evaluate(price, cal, stage)
    for name, ws in panels.items():
        for w, ref in zip(ws[-156:], pulse[name][-156:], strict=True):
            if w["origin"] != ref["origin"]:
                raise ValueError("misaligned pulse origin")
            for k, c in w["cities"].items():
                n = c["forecast_pct"]["N"]
                v = scale(n, c["forecast_pct"]["I"], c["votes"])
                previous = ref["cities"][k]["forecast_pct"]
                if previous["N"] != n or v["roll"] != (previous["M"] != n):
                    raise ValueError("different pulse pool")
                w["cities"][k] = {**c, **v}
    panels["joint"] = joint(panels, price["groups"])
    return panels


def tails(cs: list) -> dict:
    out = {}
    for q in "NB":
        values = np.array([error(c, q) for c in cs])
        out[q] = {
            "rmse": float(np.sqrt(np.mean(values**2))),
            "p90": float(np.quantile(values, 0.9)),
        }
    return out


def passes(row: dict, strict: bool) -> bool:
    delta = row["pairs"]["B"]["mae_delta_pp"]
    x, y = row["tails"]["B"], row["tails"]["N"]
    return (
        (delta < 0 if strict else delta <= 0)
        and all((v["mae_delta_pp"] or 0) <= 0 for v in row["by_side"].values())
        and x["rmse"] <= y["rmse"]
        and x["p90"] <= y["p90"]
    )


def robust(ws: list) -> dict:
    monthly = []
    yearly = Counter()
    first = []
    last = {}
    for i, w in enumerate(ws):
        diff = 0.0
        for k, c in w["cities"].items():
            if not c["roll"]:
                continue
            diff += error(c, "B") - error(c, "N")
            if k not in last or i - last[k] >= 6:
                first.append(c)
            last[k] = i
        monthly.append(diff)
        yearly[w["origin"][:4]] += diff
    best = min(range(len(ws) - 11), key=lambda j: sum(monthly[j : j + 12]))
    return {
        "first": paired(first, "B", "N"),
        "annual_error_sum_delta": dict(yearly),
        "drop_two": sum(monthly) - sum(sorted(yearly.values())[:2]),
        "best_start": ws[best]["origin"],
        "drop_year_window": sum(monthly) - sum(monthly[best : best + 12]),
        "prior": sum(monthly[:-55]),
    }


def study(parent: dict, price: dict, cal: dict, stage: str) -> dict:
    panels = rescale(price, cal, stage)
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
            if (
                row["scores"]["N"]
                != parent[stage]["reports"][name][period]["scores"]["N"]
            ):
                raise ValueError("changed reference scores")
            cs = [c for w in periods[period] for c in w["cities"].values()]
            if len(cs) != row["n"]:
                raise ValueError("unequal tail samples")
            row["tails"] = tails(cs)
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
        "improved": sum(error(c, "B") < error(c, "N") for c in actions),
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
    file = "scripts/analysis/run_city_band_scale.py"
    return {
        **parent,
        "kind": "city_band_scale_v1",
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
