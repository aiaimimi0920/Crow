"""Annual direction after the known base rolls forward; not a new annual target."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .run_city_monthly_projection import spaced
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_ANNUAL_ROLLOFF_PROTOCOL_20261213.md"
PROTOCOL_SHA = "77dfbe502b2e3de3160d72cc7291aca03fa6d01da9b06f21c43a61724d9d61b1"
SOURCE = "scripts/analysis/run_city_monthly_projection.py"
SOURCE_SHA = "73963a10edfef789d9cc142d10e5ff110ce67cda4d4f13ed91f98c52d21b2668"


def exposure(ticks: list[int], gap: int) -> int:
    if gap not in (1, 2) or len(ticks) != 12:
        raise ValueError("invalid annual path")
    full = prod(ticks) - 1000**12
    remaining = prod(ticks[6 + gap :]) - 1000 ** (6 - gap)
    return direction(full) if full * remaining < 0 else 0


def signals(
    cal: Calendar, m: date, at: date, gap: int, cities: list[str]
) -> dict[str, int]:
    months = [add_months(m, i) for i in range(-11, 1)]
    if months[0] < min(cal):
        return {}
    if any(cal[i][0] > at for i in months):
        raise ValueError("unpublished annual return")
    return {
        k: exposure([round(cal[i][1][k] * 10) for i in months], gap) for k in cities
    }


def decide(f: dict, local: int | None, basket: list[int]) -> dict:
    if local is None:
        return forecast(f, (False, False, False), local=None, votes=None)
    if len(basket) != 16:
        raise ValueError("incomplete reference panel")
    s = direction(f["B"])
    city = bool(s and local == s)
    votes = basket.count(s) if s else 0
    return forecast(
        f, (city and votes >= 9, city, votes >= 9), local=local, votes=votes
    )


def focus(ws: list[dict]) -> dict:
    def subset(block: list[dict]) -> dict:
        cs = [c for w in block for c in w["cities"].values()]
        return {k: paired(cs, k, "X") for k in "BMN"}

    monthly = [subset([w])["B"]["net"] for w in ws]
    best = max(range(len(ws) - 11), key=lambda j: sum(monthly[j : j + 12]))
    return {
        "weak_market": subset(ws[-52:-4]),
        "last_five": subset(ws[-5:]),
        "other_years": subset(
            [w for w in ws if w["origin"][:4] not in ("2014", "2021")]
        ),
        "removed": [ws[best]["origin"], ws[best + 11]["origin"]],
        "other_months": subset(ws[:best] + ws[best + 12 :]),
        "spaced": spaced(ws),
    }


def build() -> dict:
    _verified(ROOT / SOURCE, SOURCE_SHA)
    _, ref, *_ = load_inputs()

    def rule(cal: Calendar, w: dict, _data: dict) -> dict:
        m = date.fromisoformat(w["reference_month"] + "-01")
        at = date.fromisoformat(w["issued_on"])
        gap = 2 if w["origin"] == w["issued_on"] else 1
        if str(add_months(m, gap).replace(day=12)) != w["origin"]:
            raise ValueError("misaligned annual base")
        basket = list(signals(ref, m, at, gap, list(BASKET)).values())
        local = signals(cal, m, at, gap, list(w["cities"])) if basket else {}
        return {
            k: decide(c["forecast_pct"], local.get(k), basket)
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_annual_rolloff", rule, focus)
    doc["code_sha256"][SOURCE] = SOURCE_SHA
    checks = doc["checks"]
    group = doc["joint"]["initial"]["focus"]
    for name in ("other_years", "other_months"):
        checks[name] = group[name]["B"]["net"] > 0
    checks["spaced"] = group["spaced"]["net"] > 0
    return {**doc, "passed": all(checks.values())}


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
