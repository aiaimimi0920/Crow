"""Evaluate synchronous changes in advance payments, mortgages and climate releases."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from datetime import date
from hashlib import sha256
from itertools import combinations, pairwise

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_buyer_funds import FUND, FUND_SHA, advance_gate, latest
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_FUNDS_MOMENTUM_PROTOCOL_20261213.md"
PROTOCOL_SHA = "e76a6fe434318a950f6b160f8b13cb2964cebf8c5cdc8a529a81bb4efd5338df"
PARENT = OUTPUT_ROOT / "city-buyer-funds-20261213-v2.json"
PARENT_SHA = "470a3f63f9ef9643e23bd791a41a277a956799ed265956019feda628dd456176"
FIELDS = ("deposit_yoy_tenths", "mortgage_yoy_tenths", "climate_hundredths")


def trend(values: Sequence[int | None]) -> int:
    steps = [b - a for a, b in pairwise(values) if a is not None and b is not None]
    if len(steps) != 2:
        return 0
    return int(min(steps) > 1) - int(max(steps) < -1)


def changes(rows: list[dict], origin: str, issued: str) -> dict[str, int]:
    row = latest(rows, origin, issued)
    if row is None:
        return {}
    end = date.fromisoformat(row["observation_month"] + "-01")
    months = [str(add_months(end, j))[:7] for j in (-2, -1, 0)]
    if end.month < 4 or {"2023-03", "2023-04"}.issubset(months):
        return {}
    seq = [
        r
        for r in rows
        if r["observation_month"] in months and r["public_by_day"] < issued
    ]
    if [r["observation_month"] for r in seq] != months:
        return {}
    return {k: trend([r[k] for r in seq]) for k in FIELDS}


def decide(f: dict, n: float, local: float, signals: dict[str, int]) -> dict:
    x = f["B"]
    sign = direction(x)
    protected = n != x
    if protected and (n != -x / 2 or sign <= 0 or x != f["Z"] or x != f["D"]):
        raise ValueError("inconsistent protection")
    eligible = (
        not protected
        and x == f["Z"] == f["D"]
        and sign != 0
        and all(direction(f[k]) == sign for k in "UQT")
    )
    local_check = eligible and (local - 100) * sign <= 0
    missing = [k for k in FIELDS if signals.get(k) != -sign]
    turn = eligible and not missing
    return forecast(
        f,
        (protected or (turn and local_check), protected or turn, protected),
        signals=signals,
        confirmed=local_check,
        omitted=missing[0] if local_check and len(missing) == 1 else None,
    )


def effects(ws: list[dict]) -> dict:
    cells = [c for w in ws for c in w["cities"].values()]

    def by_side(key: str) -> dict:
        picks = [c for c in cells if c["forecast_sign"][key] != c["forecast_sign"]["N"]]
        return {
            str(s): paired([c for c in picks if c["forecast_sign"][key] == s], key, "N")
            for s in (-1, 1)
        }

    extra = {}
    for field in FIELDS:
        signs = [
            -c["forecast_sign"]["N"] * c["observed_sign"]
            for c in cells
            if c["omitted"] == field
        ]
        extra[field] = {
            "n": len(signs),
            "gained": signs.count(1),
            "lost": signs.count(-1),
        }
    return {
        "B": by_side("B"),
        "M": by_side("M"),
        "extra": extra,
        "net": paired(cells, "B", "N")["net"],
    }


def summarize(ws: list[dict]) -> dict:
    years = sorted({w["origin"][:4] for w in ws})
    annual = {y: effects([w for w in ws if w["origin"][:4] == y])["net"] for y in years}
    return {
        "all": effects(ws),
        "recent": effects(ws[-70:]),
        "weak": effects(ws[-52:-4]),
        "months": {
            w["origin"]: effects([w])
            for w in ws
            if any(
                c["forecast_pct"]["M"] != c["forecast_pct"]["N"]
                for c in w["cities"].values()
            )
        },
        "annual": annual,
        "worst_two_omitted": min(
            sum(v for y, v in annual.items() if y not in pair)
            for pair in combinations(years, 2)
        ),
    }


def build() -> dict:
    source = json.loads(_verified(FUND, FUND_SHA))
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for prior in (parent, source):
        for file, h in prior["code_sha256"].items():
            _verified(ROOT / file, h)
        for file, h in prior["inputs"].items():
            _verified(OUTPUT_ROOT / file, h)
    if (
        parent["inputs"][FUND.name] != FUND_SHA
        or source["protocol_sha256"] != parent["protocol_sha256"]
    ):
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
        r = changes(rows, t, issued)
        calls = {}
        for k, c in w["cities"].items():
            old = prior_calls[t, issued, m, k]
            result = decide(c["forecast_pct"], old["N"], values[k], r)
            if (
                result["forecast_pct"]["N"] != old["N"]
                or result["forecast_pct"]["X"] != old["X"]
            ):
                raise ValueError("changed benchmark")
            calls[k] = result
        return calls

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_funds_momentum", rule, summarize)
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
