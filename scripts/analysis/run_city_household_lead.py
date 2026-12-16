"""Test prior-quarter PBC household intent alongside price deceleration."""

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
from .city_five_panels import PRIMARY
from .city_household_source import PERIODS, PROTOCOL, PROTOCOL_SHA
from .city_reversal_metrics import paired
from .city_rise_diagnostics import gates, joint_summary
from .city_turn_gate import score
from .run_city_cycle_stress import join
from .run_city_expectations import SURVEY, SURVEY_SHA
from .run_city_magnitude_scale import history
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack
from .run_city_rise_mass import diagnostic

SOURCE = OUTPUT_ROOT / "city-household-source-20261213-v1.json"
SOURCE_SHA = "87c055b94143903234383f06260b109a0abb2e7b27b4e761987ce039d1dd6a89"


def signal(reports: dict, at: date) -> dict | None:
    last = add_months(at.replace(day=1), -3)
    q = (last.month - 1) // 3 + 1
    keys = [f"{y}Q{q}" for y in (last.year, last.year - 1)]
    if not all(k in reports for k in keys):
        return None
    a, b = (reports[k] for k in keys)
    ready = max(a["published_at"], b["published_at"])[:10]
    if ready >= str(at):
        return None
    x, y = a["tenths_pct"], b["tenths_pct"]
    if x["purchase"] is None or y["purchase"] is None:
        return None
    return {
        "reports": keys,
        "ready": ready,
        "delta": {k: x[k] - y[k] for k in ("purchase", "income", "jobs")},
    }


def decide(c: dict, lead: dict | None, ticks: list[int]) -> dict:
    pct = {k: c["forecast_pct"][k] for k in "UQTDZ"}
    z = pct["Z"]
    pct.update(dict.fromkeys("BMNX", z))
    s = direction(z)
    pace = None
    if lead is not None:
        if len(ticks) != 6:
            raise ValueError("two quarters required")
        pace = direction(prod(ticks[:3]) - prod(ticks[3:]))
        slow = pace * s < 0
        demand = lead["delta"]["purchase"] * s < 0
        confidence = all(lead["delta"][k] * s < 0 for k in ("income", "jobs"))
        if demand and confidence:
            pct["X"] = -z / 2
            if slow:
                pct["B"] = -z / 2
        if demand and slow:
            pct["M"] = -z / 2
        if confidence and slow:
            pct["N"] = -z / 2
    return {
        "pace": pace,
        "ranks": {},
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, w: dict, source: dict) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    if w["origin"][:7] != w["issued_on"][:7]:
        raise ValueError("mismatched issue month")
    lead = signal(source, at)
    cells = {
        k: decide(c, lead, history(cal, m, at, k) if lead else [])
        for k, c in w["cities"].items()
    }
    return {**{k: w[k] for k in DATES}, "lead": lead, "cities": cells}


def audit(ws: list[dict]) -> dict:
    first = []
    seen: set[str] = set()
    used = []
    by_report: dict = {}
    for w in ws:
        a = w["lead"]
        if a is None:
            continue
        used.append(w)
        current, prior = a["reports"]
        seen.update((current, prior))
        if current not in by_report:
            first.extend(w["cities"].values())
        by_report.setdefault(current, []).extend(w["cities"].values())
    if not used:
        raise ValueError("no published survey pairs")
    return {
        "months": len(used),
        "quarters": len(by_report),
        "first": paired(first, "B", "Z"),
        "by_report": {k: paired(cs, "B", "Z") for k, cs in by_report.items()},
        "omit_report": {
            q: paired(
                [
                    c
                    for w in used
                    if q not in w["lead"]["reports"]
                    for c in w["cities"].values()
                ],
                "B",
                "Z",
            )["net"]
            for q in sorted(seen)
        },
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    _verified(SURVEY, SURVEY_SHA)
    source = json.loads(_verified(SOURCE, SOURCE_SHA))
    meta, _, prices, prior = inputs()
    for module in (
        "run_city_household_lead",
        "city_household_source",
        "run_city_expectations",
        "run_city_credit_source",
        "city_expectations_source",
        "run_city_rise_mass",
        "city_rise_mass",
        "run_city_magnitude_scale",
    ):
        path = f"scripts/analysis/{module}.py"
        meta["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    rows = source["sources"]
    if (
        source["protocol_sha256"] != PROTOCOL_SHA
        or source["parent_sha256"] != SURVEY_SHA
        or tuple(r["quarter"] for r in rows) != PERIODS
        or source["extractor_sha256"]
        != meta["code_sha256"]["scripts/analysis/city_household_source.py"]
    ):
        raise ValueError("changed household source")
    meta["inputs"].update({SOURCE.name: SOURCE_SHA, SURVEY.name: SURVEY_SHA})
    reports = {r["quarter"]: r for r in rows}
    first = min(r["input_available_at"][:10] for r in rows)
    meta["first_retrieval"]["household"] = first
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        for name, p in prior.items():
            ws = p[stage]["windows"]
            if any(w["issued_on"] >= first for w in ws):
                raise ValueError("review actual retrieval clock")
            calls = [project(prices[name], w, reports) for w in ws]
            results = [
                score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)
            ]
            proxy[name][stage] = {**pack(results, p[stage]), "survey": audit(results)}
        combined = join(proxy, stage)
        primary = proxy["primary"][stage]["windows"][-len(combined) :]
        for w, origin in zip(combined, primary, strict=True):
            if w["origin"] != origin["origin"]:
                raise ValueError("changed joint clock")
            w["lead"] = origin["lead"]
        joint[stage] = {
            **joint_summary(proxy, stage),
            "survey": audit(combined),
            "direction_errors": diagnostic(combined),
        }
    checks = gates(proxy, joint)
    for name in (*PRIMARY, "joint"):
        p = joint if name == "joint" else proxy[name]
        checks[name + "_drop_report"] = (
            min(p["initial"]["survey"]["omit_report"].values()) > 0
        )
    return {
        **meta,
        "kind": "resale_household_lead_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "publication_proxy": proxy,
        "joint": joint,
        "checks": checks,
        "passed": all(checks.values()),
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
