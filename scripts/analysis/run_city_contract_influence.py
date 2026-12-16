"""Test whether one month drives a six-month volume contrast."""

from __future__ import annotations

import argparse
import json
from datetime import date
from fractions import Fraction
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_contract_check import CITIES
from .run_city_contract_transfer import days, growth, observations
from .run_city_contract_transfer import focus as previous
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CONTRACT_INFLUENCE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "8f06719eefdd02dd2b9b06a943da144024177e8b8cccbea48952572abce28256"
PARENT = OUTPUT_ROOT / "city-contract-transfer-20261213-v1.json"
PARENT_SHA = "08fccc330db30058fcbdd9cc0b3314355c7526043dbe46325ffce12ef778d156"
SOURCE = ROOT / "scripts/analysis/run_city_contract_transfer.py"
SOURCE_SHA = "b1470402d77bb16b704f1df038e32ea37ab7aa48e59624a0ce6de323f9dc93ff"


def influence(
    records: dict, t: str, direct: bool = False
) -> tuple[dict | None, dict | None]:
    q = growth(records, t, direct)
    if not q or not q["normalized"]:
        return q, None
    months = [add_months(date.fromisoformat(t).replace(day=1), i) for i in range(-6, 0)]
    limits = []
    for i, m in enumerate(months):
        values = [
            int(r["units"])
            for r in records[m]
            if r["public_by_day"] < t
            and not (direct and r.get("verification") == "indexed")
        ]
        total = q["before"] if i < 3 else q["after"]
        rest = total[1] - max(values) if i < 3 else total[0] - min(values)
        limits.append(Fraction(rest, total[2] - days(m, t)))
    before, after = q["before"], q["after"]
    flags = [v < Fraction(after[0], after[2]) for v in limits[:3]] + [
        v > Fraction(before[1], before[2]) for v in limits[3:]
    ]
    return q, {
        "single": flags,
        "both": all(flags) and min(limits[3:]) > max(limits[:3]),
    }


def decide(f: dict, t: str, records: dict | None) -> dict:
    q, r = influence(records, t) if records else (None, None)
    _, direct = influence(records, t, True) if records else (None, None)
    x = f["B"]
    eligible = direction(x) < 0 and x == f["Z"] == f["D"]
    change = eligible and r is not None
    strict = eligible and direct is not None and all(direct["single"])
    one = change and r is not None and all(r["single"])
    two = change and r is not None and r["both"]
    result = forecast(
        f,
        (one, two, False),
        quantity=q,
        stability=r,
        direct_pct=-x / 2 if strict else x,
        prior_pct=-x / 2 if change else x,
    )
    if change:
        result["forecast_pct"]["N"] = x / 2
        if direction(x / 2) != direction(x):
            raise ValueError("amplitude control changed direction")
    return result


def excluded(ws: list[dict], k: str) -> dict:
    rows = []
    for w in ws:
        c = w["cities"][k]
        x = c["prior_pct"]
        if x != c["forecast_pct"]["B"]:
            rows.append(
                {
                    **c,
                    "forecast_sign": {**c["forecast_sign"], "prior": direction(x)},
                    "forecast_pct": {**c["forecast_pct"], "prior": x},
                }
            )
    return paired(rows, "B", "prior")


def focus(ws: list[dict]) -> dict:
    out = previous(ws)
    block = ws[-34:]
    for period, rows in (
        ("all", block),
        ("early", block[:18]),
        ("prior", block[18:]),
        ("without_rally", block[:-5]),
        ("rally", block[-5:]),
    ):
        for k in CITIES:
            out[period][k]["filtered"] = excluded(rows, k)
    return out


def build() -> dict:
    _verified(SOURCE, SOURCE_SHA)
    prior = json.loads(_verified(PARENT, PARENT_SHA))
    data = observations()

    def rule(_cal: Calendar, w: dict, _unused: dict) -> dict:
        t = w["origin"]
        enabled = "2023-07-12" <= t <= "2026-04-12"
        return {
            k: decide(c["forecast_pct"], t, data.get(k) if enabled else None)
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_contract_influence", rule, focus)
    for path, h in prior["code_sha256"].items():
        _verified(ROOT / path, h)
        doc["code_sha256"][path] = h
    doc["code_sha256"][SOURCE.relative_to(ROOT).as_posix()] = SOURCE_SHA
    doc["inputs"][PARENT.name] = PARENT_SHA
    checks = doc["checks"]
    for stage, g in doc["joint"].items():
        for name, p in doc["publication_proxy"].items():
            old = prior["publication_proxy"][name][stage]["windows"]
            for w, u in zip(p[stage]["windows"], old, strict=True):
                if w["origin"] != u["origin"] or any(
                    c["prior_pct"] != u["cities"][k]["forecast_pct"]["B"]
                    or c["quantity"] != u["cities"][k]["quantity"]
                    for k, c in w["cities"].items()
                ):
                    raise ValueError("changed historical growth rule")
        for period in ("early", "all", "without_rally"):
            for k, r in g["focus"][period].items():
                b = r["changes"]["B"]
                checks[f"{stage}_{period}_{k}"] = (
                    b["net"] >= int(stage == "initial" and period != "early")
                    and b["mae_delta_pp"] <= 0
                )
    magnitude = all(
        r["changes"]["N"]["mae_delta_pp"] < 0
        and not r["changes"]["N"]["lost"]
        and not r["changes"]["N"]["gained"]
        for g in doc["joint"].values()
        for period in ("all", "without_rally")
        for r in g["focus"][period].values()
    )
    return {
        **doc,
        "passed": all(checks.values()),
        "magnitude_only": magnitude,
        "verified_on": "2026-12-13",
        **{
            k: prior[k]
            for k in (
                "early_sha256",
                "supplement_sha256",
                "shenzhen_sha256",
                "beijing_sha256",
            )
        },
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
