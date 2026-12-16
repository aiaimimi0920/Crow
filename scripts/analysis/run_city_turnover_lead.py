"""Test sustained turnover recovery while lagged prices still point the other way."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_five_panels import load_inputs
from .city_paired_study import summarize
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_regime import _verified
from .run_city_weekly_turnover import DOCS, PAIRS, SOURCE, SOURCE_SHA, checks, focus

PROTOCOL = DOCS / "CITY_TURNOVER_LEAD_PROTOCOL_20261213.md"
PROTOCOL_SHA = "9a69ee2380c198e7a4371a1475420625efacbbcfd0e5d74d99ae7f1c7d0cf59c"
PRIOR = OUTPUT_ROOT / "city-weekly-turnover-20261213-v1.json"
PRIOR_SHA = "92ed6a335e30e352e61562005172d94a8534df19f8fe133a6789237b8456765d"


def decide(c: dict, quarter: int, last: dict | None) -> dict:
    pct = {k: c["forecast_pct"][k] for k in "UQTD"}
    d = pct["D"]
    v = c["volume"]
    pct.update(dict.fromkeys("BMNXYZ", d))
    if v and direction(d):
        price = quarter * d > 0
        week = v["week"] * d < 0
        annual = v["year"] * d > 0
        lag = bool(last and last["week"] * d < 0)
        conditions = {
            "B": price and week and annual and lag,
            "M": price and week and annual,
            "N": price and week and lag,
            "X": week and annual and lag,
            "Y": price and annual and lag,
            "Z": price and week,
        }
        for key, yes in conditions.items():
            if yes:
                pct[key] = -d / 2
    return {
        "volume": v,
        "previous_week": last["week"] if last else None,
        "quarter": quarter,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
    }


def project(cal: Calendar, w: dict, prior: dict | None) -> dict:
    t = date.fromisoformat(w["origin"])
    if prior and (
        prior["origin"] != str(add_months(t, -1))
        or prior["issued_on"] >= w["issued_on"]
    ):
        raise ValueError("non-adjacent turnover history")
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, i) for i in (-2, -1, 0)]
    cells = {}
    for city, c in w["cities"].items():
        quarter = 0
        if c["volume"]:
            if any(str(cal[i][0]) > w["issued_on"] for i in months):
                raise ValueError("late price input")
            ticks = [cal[i][1][city] * 10 for i in months]
            if any(v != round(v) or v <= 0 for v in ticks):
                raise ValueError("invalid price precision")
            quarter = direction(prod(round(v) for v in ticks) - 1000**3)
        last = prior["cities"][city]["volume"] if prior else None
        cells[city] = decide(c, quarter, last)
    return {**{k: w[k] for k in DATES}, "report": w["report"], "cities": cells}


def summary(rows: list[dict]) -> dict:
    stats = summarize(rows, tuple(p.replace("W", "Z") for p in PAIRS))
    due: dict[str, date] = {}
    first = []
    phases: list[list] = [[] for _ in range(6)]
    other = []
    seen = both = 0
    for w in rows:
        day = date.fromisoformat(w["origin"])
        for city, c in w["cities"].items():
            seen += c["volume"] is not None
            both += c["volume"] is not None and c["previous_week"] is not None
            phases[(day.month - 1) % 6].append(c)
            if w["origin"] != "2022-07-12":
                other.append(c)
            if c["forecast_sign"]["B"] != c["forecast_sign"]["D"] and day >= due.get(
                city, day
            ):
                first.append(c)
                due[city] = add_months(day, 6)
    return {
        **stats,
        "available": seen,
        "both": both,
        "omit_known": paired(other, "B", "D"),
        "phases": [paired(cs, "B", "D") for cs in phases],
        "separated": paired(first, "B", "D"),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    _verified(SOURCE, SOURCE_SHA)
    old = json.loads(_verified(PRIOR, PRIOR_SHA))
    for k, h in old["code_sha256"].items():
        _verified(ROOT / k, h)
    for k, h in old["inputs"].items():
        _verified(OUTPUT_ROOT / k, h)
    meta, _, prices, _, _ = load_inputs()
    if old["source_sha256"] != SOURCE_SHA or old["retrieval"] != meta["retrieval"]:
        raise ValueError("changed turnover or receipt")
    proxy: dict = {}
    for name, stages in old["publication_proxy"].items():
        proxy[name] = {}
        for stage, b in stages.items():
            ws = b["windows"]
            calls = [
                project(prices[name], w, ws[i - 1] if i else None)
                for i, w in enumerate(ws)
            ]
            rows = [
                score(prices[name], call, w) for call, w in zip(calls, ws, strict=True)
            ]
            result: dict = {
                "windows": rows,
                "all": summary(rows),
                "recent": summary(rows[-70:]),
            }
            for period in ("all", "recent"):
                if any(
                    result[period]["scores"][k] != b[period]["scores"][k]
                    for k in "UQTD"
                ):
                    raise ValueError("changed controls")
            proxy[name][stage] = result
    groups = {s: focus(proxy, s) for s in ("initial", "revision")}
    six = {s: summary(group) for s, group in groups.items()}
    local = {
        s: summary([{**w, "cities": {"扬州": w["cities"]["扬州"]}} for w in group])
        for s, group in groups.items()
    }
    gates = checks(proxy, six)
    gates.update(
        omit_2024=six["initial"]["omit_year"]["2024"]["B-D"] > 0,
        six_revision=six["revision"]["pairs"]["B-D"]["net"] >= 0,
    )
    return {
        **old,
        "kind": "resale_turnover_lead_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": {
            **old["code_sha256"],
            "scripts/analysis/run_city_turnover_lead.py": sha256(
                Path(__file__).read_bytes()
            ).hexdigest(),
        },
        "inputs": {**old["inputs"], PRIOR.name: PRIOR_SHA},
        "publication_proxy": proxy,
        "six": six,
        "yangzhou": local,
        "checks": gates,
        "passed": all(gates.values()),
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
