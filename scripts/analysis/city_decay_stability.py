"""Post-hoc sensitivity: resample consecutive months with all four cities together."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import mean, quantiles

from src.analysis.six_month.__main__ import OUTPUT_ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_decay import pct
from .city_decay_metrics import period
from .run_city_regime import _verified

FROZEN = OUTPUT_ROOT / "city-decay-20261212-v1.json"
DIGEST = "b535da2ff28f4f509aeb65a6cdcb16588b78005da1e12abe1138a48b3ebfd39d"
SEED = 20261212
DRAWS = 4000


def _matrix(ends: list[dict], days: list[dict]) -> list[dict]:
    # The common cohort uses 128 (or 152) unique last-observation months.
    # Drop the last end-of-month origin and the first day-12 origin.
    if len(ends) != len(days):
        raise ValueError("unbalanced schedules")
    rows: list[dict] = []
    for a, b in zip(ends[:-1], days[1:], strict=True):
        if (
            a["status"] != "paired"
            or b["status"] != "paired"
            or a["last_observation"] != b["last_observation"]
            or a["lag"] != 1
            or b["lag"] != 2
            or str(add_months(date.fromisoformat(a["origin"]).replace(day=1), 1))[:7]
            != b["origin"][:7]
        ):
            raise ValueError("expected matched consecutive forecast vintages")
        if rows and str(add_months(rows[-1]["last"], 1))[:7] != a["last_observation"]:
            raise ValueError("gap in matched cohorts")
        cities = {}
        for city in TRAIN_CITIES:
            right = b["cities"][city]
            row = {}
            for age in range(2, 9):
                cell, i = (a["cities"][city], 0) if age == 2 else (right, age - 3)
                y = pct([cell["observed_log"][i]])
                estimates = cell["predicted_log"]
                row[f"age_{age}"] = abs(pct([estimates["joint"][i]]) - y) - abs(
                    pct([estimates["half_guard"][i]]) - y
                )
            row["early"] = mean(row[f"age_{j}"] for j in range(2, 5))
            row["late"] = mean(row[f"age_{j}"] for j in range(5, 9))
            row["late_minus_early"] = row["late"] - row["early"]
            row["terminal_decay_day_12"] = (
                right["errors_pp"]["decay"] - right["errors_pp"]["half_guard"]
            )
            cities[city] = row
        rows.append(
            {
                "last": date.fromisoformat(a["last_observation"] + "-01"),
                "cities": cities,
            }
        )
    return rows


def blocks(values: dict[str, list[float]], length: int, draws: int = DRAWS) -> dict:
    """Circular moving blocks: one common index draw per metric, no i.i.d. city rows."""
    n = len(next(iter(values.values())))
    if not 1 <= length <= n or any(len(v) != n for v in values.values()):
        raise ValueError("invalid block length or unpaired metrics")
    rng = Random(SEED)
    samples: dict[str, list[float]] = {key: [] for key in values}
    for _ in range(draws):
        indices: list[int] = []
        while len(indices) < n:
            start = rng.randrange(n)
            indices.extend(
                (start + j) % n for j in range(min(length, n - len(indices)))
            )
        for k, v in values.items():
            samples[k].append(sum(v[i] for i in indices) / n)
    result = {}
    for k, series in samples.items():
        cuts = quantiles(series, n=40, method="inclusive")
        result[k] = {
            "mean_pp": mean(values[k]),
            "p025_pp": cuts[0],
            "p975_pp": cuts[-1],
        }
    return result


def cohort(ends: list[dict], days: list[dict]) -> dict:
    data = _matrix(ends, days)
    if len(data) < 24:
        raise ValueError("insufficient consecutive cohorts")
    keys = data[0]["cities"][TRAIN_CITIES[0]].keys()
    values = {k: [mean(c[k] for c in r["cities"].values()) for r in data] for k in keys}
    return {
        "months": len(data),
        "city_rows": len(data) * len(TRAIN_CITIES),
        "first_last_observation": str(data[0]["last"])[:7],
        "final_last_observation": str(data[-1]["last"])[:7],
        "by_city": {
            city: {k: mean(r["cities"][city][k] for r in data) for k in keys}
            for city in TRAIN_CITIES
        },
        "blocks": {size: blocks(values, size) for size in (12, 24)},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    target = safe_output(parser.parse_args().output)
    original = json.loads(_verified(FROZEN, DIGEST))["publication_proxy"]
    end = original["month_end"]["windows"]
    day = original["day_12"]["windows"]
    report = {
        "kind": "city_decay_posthoc_block_sensitivity_v1",
        "input_sha256": DIGEST,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "draws": DRAWS,
        "seed": SEED,
        "clock": "publication_proxy",
        "verified_forecast_accuracy": None,
        "limitations": [
            "Age split chosen after seeing the results, not a forecast rule.",
            "Circular block percentiles describe sensitivity, not calibrated confidence intervals.",
            "Age metrics: joint minus half_guard, individual monthly absolute errors.",
            "Terminal metric: decay minus half_guard, next 12th, matched cohort only.",
        ],
        "reviewed": cohort(
            [w for w in end if period(w) == "reviewed"],
            [w for w in day if period(w) == "reviewed"],
        ),
        "all": cohort(end, day),
    }
    data = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(data)
    print(target, sha256(data.encode()).hexdigest())


if __name__ == "__main__":
    main()
