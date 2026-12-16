"""Cross-market first passage when local momentum is still in the old direction."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .run_city_funds_downside import summarize
from .run_city_inventory_brake import frozen
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PACE_CROSSING_PROTOCOL_20261213.md"
PROTOCOL_SHA = "4d9a30beb7cbdb1417b614e22e6e96516c97793c59482696f46b1b71672507ad"
PARENT = OUTPUT_ROOT / "city-pace-partition-20261213-v1.json"
PARENT_SHA = "31ed063d9b92adde0c317d90e32c7ae7e111c7e857ee3a6c0ec35568a0037385"


def fading(values: list[int], s: int) -> bool:
    if len(values) != 4 or s not in (-1, 1):
        raise ValueError("need four months and a direction")
    return (values[-1] - 1000) * s > 0 and s * (
        (2 * values[-1] + s) ** 3 - prod(2 * v - s for v in values[:-1])
    ) < 0


def crossing(counts: list[int], n: int) -> bool:
    return len(counts) == 4 and 2 * max(counts[:-1]) <= n < 2 * counts[-1]


def snapshots(
    ref: Calendar, prices: dict, end: date, at: str
) -> list[tuple[dict, dict]]:
    out = []
    for j in range(-3, 1):
        m = add_months(end, j)
        if any(m not in cal or str(cal[m][0]) > at for cal in [ref, *prices.values()]):
            return []
        market = {
            k: round(v * 10) for cal in prices.values() for k, v in cal[m][1].items()
        }
        basket = {k: round(v * 10) for k, v in ref[m][1].items()}
        if len(market) != 52 or len(basket) != 16 or market.keys() & basket.keys():
            raise ValueError("invalid market coverage")
        out.append((market, basket))
    return out


def decide(f: dict, old: dict, k: str, rows: list[tuple[dict, dict]]) -> dict:
    x = f["B"]
    prior = old["B"] != x
    if (
        old["X"] != x
        or any(old[j] != f[j] for j in "UQTDZ")
        or (prior and (old["B"] != -x / 2 or x <= 0 or x != f["Z"] or x != f["D"]))
    ):
        raise ValueError("changed partition forecast")
    s = direction(x)
    eligible = (
        not prior
        and bool(rows)
        and s != 0
        and x == f["Z"] == f["D"]
        and fading([market[k] for market, _ in rows], s)
    )
    counts = (
        [
            [
                sum((v - 1000) * s <= 0 for city, v in row[i].items() if city != k)
                for row in rows
            ]
            for i in range(2)
        ]
        if eligible
        else [[], []]
    )
    main = crossing(counts[0], 51)
    ref = crossing(counts[1], 16)
    return forecast(
        f,
        (prior or (main and ref), prior or main, prior),
        reference=ref,
        market=main,
        counts=counts,
    )


def focus(ws: list[dict]) -> dict:
    def subset(group: list[dict]) -> dict:
        cells = []
        for w in group:
            for c in w["cities"].values():
                pct = dict(c["forecast_pct"])
                pct["R"] = -pct["X"] / 2 if c["reference"] else pct["N"]
                cells.append(
                    {
                        **c,
                        "forecast_pct": pct,
                        "forecast_sign": {k: direction(x) for k, x in pct.items()},
                    }
                )
        return {
            str(s): {
                key: paired(
                    [c for c in cells if c["forecast_sign"]["N"] == s], key, "N"
                )
                for key in "BMR"
            }
            for s in (-1, 1)
        }

    return {
        **summarize(ws),
        "sides": subset(ws),
        "weak_sides": subset(ws[-52:-4]),
        "outside_two": subset(
            [w for w in ws if w["origin"][:4] not in ("2014", "2021")]
        ),
        "months": {
            w["origin"]: subset([w])
            for w in ws
            if any(c["market"] or c["reference"] for c in w["cities"].values())
        },
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    old = frozen(parent)
    _, ref, prices, *_ = load_inputs()

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= min(
            parent["credit_first_available_day"], parent["inventory_available_at"][:10]
        ):
            raise ValueError("review acquisition clock")
        rows = snapshots(ref, prices, date.fromisoformat(m + "-01"), issued)
        return {
            k: decide(c["forecast_pct"], old[t, issued, m, k], k, rows)
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_pace_crossing", rule, focus)
    events(doc)
    doc["code_sha256"].update(parent["code_sha256"])
    doc["inputs"][PARENT.name] = PARENT_SHA
    for key in ("inventory_available_at", "credit_first_available_day"):
        doc[key] = parent[key]
    return gates(doc)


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
