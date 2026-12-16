"""Paired advance-payment and climate study, relative to locked rebound protection."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from itertools import combinations

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .run_city_buyer_funds_source import PROTOCOL, PROTOCOL_SHA
from .run_city_isolated_pullback import PARENT, PARENT_SHA
from .run_city_regime import _verified

FUND = OUTPUT_ROOT / "city-buyer-funds-source-20261213-v1.json"
FUND_SHA = "91d1190c7264c971341a6df6e6598d132b7262515f1dc513342f9c1d89379a73"


def latest(rows: list[dict], origin: str, issued: str) -> dict | None:
    cutoff = str(add_months(date.fromisoformat(origin).replace(day=1), -2))[:7]
    return next(
        (
            r
            for r in reversed(rows)
            if r["public_by_day"] < issued and r["observation_month"] >= cutoff
        ),
        None,
    )


def strength(row: dict | None) -> int:
    if (
        row is None
        or row["deposit_yoy_tenths"] is None
        or row["deposit_yoy_tenths"] <= 0
    ):
        return 0
    mortgage = row["mortgage_yoy_tenths"]
    if mortgage is None or row["deposit_yoy_tenths"] - mortgage <= 1:
        return 1
    climate = row["climate_hundredths"]
    return 3 if climate is not None and climate >= 9500 else 2


def decide(f: dict, prior: float, local: float, row: dict | None) -> dict:
    x = f["B"]
    eligible = x == f["Z"] == f["D"]
    protect = prior != x
    if protect and (not eligible or direction(x) <= 0 or prior != -x / 2):
        raise ValueError("unexpected protected direction")
    level = strength(row) if eligible and direction(x) < 0 and local > 100 else 0
    return forecast(
        f,
        (protect or level == 3, protect or level >= 2, protect),
        funds_month=None if row is None else row["observation_month"],
        level=level,
    )


def increments(ws: list[dict]) -> dict:
    out = {}
    for level in (1, 2, 3):
        by_month = {}
        for w in ws:
            triggers = [
                c["observed_sign"] for c in w["cities"].values() if c["level"] >= level
            ]
            if triggers:
                by_month[w["origin"]] = [
                    triggers.count(1),
                    triggers.count(-1),
                    triggers.count(0),
                ]
        out[str(level)] = {
            "months": by_month,
            "counts": [sum(v[i] for v in by_month.values()) for i in range(3)],
        }
    return out


def summarize(ws: list[dict]) -> dict:
    years = sorted({w["origin"][:4] for w in ws})
    annual = {
        y: increments([w for w in ws if w["origin"][:4] == y])["3"]["counts"]
        for y in years
    }
    total = paired([c for w in ws for c in w["cities"].values()], "B", "N")
    worst = min(
        sum(v[0] - v[1] for y, v in annual.items() if y not in pair)
        for pair in combinations(years, 2)
    )
    return {
        "all": increments(ws),
        "recent": increments(ws[-70:]),
        "weak": increments(ws[-52:-4]),
        "added": total,
        "annual": annual,
        "worst_two_omitted": worst,
    }


def advance_gate(g: dict, stage: str) -> bool:
    b, n = (g["scores"][k] for k in "BN")
    return (
        b["hits"] >= n["hits"] + int(stage == "initial")
        and b["directional_n"] >= n["directional_n"]
        and b["balanced"] >= n["balanced"]
        and b["mae_pp"] <= n["mae_pp"] + EPSILON_PP
        and all(g["by_truth"][s]["B-N"]["net"] >= 0 for s in ("-1", "1"))
    )


def build() -> dict:
    source = json.loads(_verified(FUND, FUND_SHA))
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for prior in (parent, source):
        for file, h in prior["code_sha256"].items():
            _verified(ROOT / file, h)
        for file, h in prior["inputs"].items():
            _verified(OUTPUT_ROOT / file, h)
    if source["protocol_sha256"] != PROTOCOL_SHA:
        raise ValueError("changed extraction protocol")
    rows = source["sources"]
    prior_calls = {
        (w["origin"], w["issued_on"], w["reference_month"], k): c["forecast_pct"]
        for p in parent["publication_proxy"].values()
        for group in p.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }

    def rule(cal: Calendar, w: dict, _unused: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        day, values = cal[date.fromisoformat(m + "-01")]
        if str(day) > issued or issued >= source["input_available_at"][:10]:
            raise ValueError("changed data clock")
        r = latest(rows, t, issued)
        calls = {}
        for k, c in w["cities"].items():
            old = prior_calls[t, issued, m, k]
            result = decide(c["forecast_pct"], old["B"], values[k], r)
            if (
                result["forecast_pct"]["N"] != old["B"]
                or result["forecast_pct"]["X"] != old["X"]
            ):
                raise ValueError("changed benchmark")
            calls[k] = result
        return calls

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_buyer_funds", rule, summarize)
    for artifact, h, prior in ((PARENT, PARENT_SHA, parent), (FUND, FUND_SHA, source)):
        doc["code_sha256"].update(prior["code_sha256"])
        doc["inputs"][artifact.name] = h
    checks = doc["checks"]
    for name in ("primary", "external", "joint"):
        g = doc["joint"] if name == "joint" else doc["publication_proxy"][name]
        for stage in ("initial", "revision"):
            for period in ("all", "recent"):
                checks[f"{name}_{stage}_{period}_funds"] = advance_gate(
                    g[stage][period], stage
                )
    checks["additional_years"] = (
        doc["joint"]["initial"]["focus"]["worst_two_omitted"] > 0
    )
    return {
        **doc,
        "funds_available_at": source["input_available_at"],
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
