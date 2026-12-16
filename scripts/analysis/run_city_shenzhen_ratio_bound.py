"""Certify a ceiling on Shenzhen reversal gains without inferring household balances."""

from __future__ import annotations

import argparse
import json
from datetime import date
from fractions import Fraction
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .run_city_local_cashflow import SZ, SZ_SHA, signal
from .run_city_regime import _verified

PROTOCOL = (
    ROOT / "docs/analysis/six-month/CITY_SHENZHEN_RATIO_BOUND_PROTOCOL_20261213.md"
)
PROTOCOL_SHA = "33b6ab36f6db2400233b53d1e810fcc975745dccac76bb5e24cd37a0325bfe1d"
PARENT = OUTPUT_ROOT / "city-local-cashflow-20261213-v1.json"
PARENT_SHA = "bb6f9ce92f6da40db597fc607b3af04d1e01cab8162307265348b35decbd7d67"
# Units of 0.01 hundred million yuan. Allow two rounded flows and a rounded balance.
ERR = 2


def necessary(loan: list[int], saving: list[int]) -> dict:
    """Outer interval for the middle ratio; passing does not prove a trigger."""
    a, b, c = loan
    x, y, z = saving
    if c - b + 2 * ERR <= 0:
        return {"excluded": "nonpositive_loan"}
    # R2>R1 requires dL2-R1*dS2>0. If S2>=S0, acceleration
    # additionally requires dL2-R1*dS2 > dL1-R1*dS1.
    inequalities = [(c - b + 2 * ERR, z - y - 2 * ERR)]
    if z - x >= 2 * ERR:
        inequalities.append((c - 2 * b + a + 4 * ERR, z - 2 * y + x - 4 * ERR))
    low = Fraction(0)
    high = None
    for num, den in inequalities:
        if den < 0:
            low = max(low, Fraction(num, den))
        elif den > 0:
            limit = Fraction(num, den)
            high = min(high, limit) if high is not None else limit
        elif num <= 0:
            return {"excluded": "inconsistent"}
    return {
        "lower": str(low),
        "upper": str(high) if high is not None else None,
        "excluded": "empty_interval" if high is not None and low >= high else None,
    }


def linked(data: dict, may: Fraction) -> dict:
    """Under continuity across 2024/25, can an August trigger escape April?"""
    oct_, dec, jan, apr, m = [
        data[k] for k in ("2024-10", "2024-12", "2025-01", "2025-04", "2025-05")
    ]
    floor = dec["saving"] - ERR
    old_s = oct_["saving"] - dec["saving"]
    old_l = oct_["loan"] - dec["loan"]
    # For year-end deposits D>=floor, bound Rjan by
    # (may*(D+S_may_min) - (L_may-L_jan)_max) / (D+S_jan_max).
    gap = m["loan"] - jan["loan"] + 2 * ERR
    ms, js = m["saving"] - ERR, jan["saving"] + ERR
    if not (
        floor + old_s - ERR > 0 and old_s < apr["saving"] and 0 < ms <= js and gap > 0
    ):
        raise ValueError("unverified monotonicity")
    jan_min = (may * (floor + ms) - gap) / (floor + js)
    latest = apr["loan"] - jan["loan"] - 2 * ERR
    fall = jan["saving"] - apr["saving"] - 2 * ERR
    rise = jan["saving"] - old_s - 2 * ERR
    if min(latest, fall, rise, jan_min) <= 0:
        raise ValueError("unverified growth")
    # Multiply both ratio changes by the same positive April balance.
    # (D+S_apr_max)/(D+S_oct_min) decreases as D increases.
    now = latest + jan_min * fall
    prev = max(Fraction(0), jan["loan"] - old_l + 2 * ERR - jan_min * rise)
    prev *= Fraction(floor + apr["saving"] + ERR, floor + old_s - ERR)
    return {
        "december_floor": floor,
        "january_lower": str(jan_min),
        "new_min": str(now),
        "old_max": str(prev),
        "forced": now > prev,
    }


def ceiling(calls: list[dict], forced: bool) -> dict:
    possibles = [c for c in calls if c["actual"] > 0 and not c["bound"]["excluded"]]
    linked_gains = sum(c["end"] == "2025-08" for c in possibles)
    losses = sum(c["end"] == "2025-04" and c["actual"] < 0 for c in calls)
    # Either no August win, or every eligible April error is unavoidable.
    cost = min(linked_gains, losses) if forced else 0
    return {
        "independent_upper": len(possibles),
        "linked_upper": len(possibles) - cost,
        "august_gains_at_most": linked_gains,
        "april_losses_if_triggered": losses if forced else None,
    }


def audit(ws: list[dict], data: dict, forced: bool) -> dict:
    calls = []
    eligible = 0
    for i, w in enumerate(ws):
        c = w["cities"]["深圳"]
        if not (c["eligible"] and c["regime"]):
            continue
        eligible += 1
        if c["forecast_sign"]["N"] != -1:
            raise ValueError("not a reversal")
        if i < 3:
            continue
        prior = ws[i - 3]
        if str(add_months(date.fromisoformat(prior["origin"]), 3)) != w["origin"]:
            raise ValueError("shifted origin")
        ticket = signal(data, "深圳", prior["origin"], prior["issued_on"])
        if (ticket and ticket["end"]) != (c["delayed"] and c["delayed"]["end"]):
            raise ValueError("shifted report")
        if not ticket:
            continue
        end = ticket["end"]
        # Without continuity, only use contrasts entirely within the same year.
        bound: dict
        if end[-2:] >= "04" and ticket["inc"][0] + 2 * ERR <= 0:
            bound = {"excluded": "nonpositive_loan"}
        elif end[-2:] >= "07":
            months = [end[:5] + f"{int(end[-2:]) - i:02}" for i in (6, 3, 0)]
            bound = necessary(
                [data[m]["loan"] for m in months], [data[m]["saving"] for m in months]
            )
        else:
            bound = {"excluded": None}
        calls.append(
            {
                "origin": w["origin"],
                "issued": ticket["issued"],
                "end": end,
                "actual": c["observed_sign"],
                "bound": bound,
            }
        )
    return {
        "n": len(ws),
        "eligible": eligible,
        "calls": calls,
        **ceiling(calls, forced),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    src = json.loads(_verified(SZ, SZ_SHA))
    if parent["inputs"][SZ.name] != SZ_SHA:
        raise ValueError("changed source")
    for f, h in parent["code_sha256"].items():
        _verified(ROOT / f, h)
    data = {r["observation_month"]: r for r in src["sources"]}
    points = [data["2025-" + m] for m in ("02", "05", "08")]
    aug = necessary([r["loan"] for r in points], [r["saving"] for r in points])
    cert = linked(data, Fraction(aug["lower"]))
    groups = [
        g
        for g in parent["publication_proxy"].values()
        if "深圳" in g["initial"]["windows"][0]["cities"]
    ]
    (group,) = groups
    return {
        "kind": "shenzhen_conditional_hit_ceiling",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": {
            **parent["code_sha256"],
            "scripts/analysis/run_city_shenzhen_ratio_bound.py": sha256(
                (
                    ROOT / "scripts/analysis/run_city_shenzhen_ratio_bound.py"
                ).read_bytes()
            ).hexdigest(),
        },
        "inputs": {PARENT.name: PARENT_SHA, SZ.name: SZ_SHA},
        "verified_forecast_accuracy": None,
        "historical_vintage_verified": False,
        "input_available_at": src["input_available_at"],
        "endpoint_error": ERR,
        "august": aug,
        "continuity": cert,
        "stages": {
            k: audit(group[k]["windows"], data, cert["forced"])
            for k in ("initial", "revision")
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
