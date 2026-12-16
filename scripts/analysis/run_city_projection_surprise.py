"""One-step resale surprises known at issue time, scored against equal-budget alerts."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import log1p
from statistics import mean

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .run_city_monthly_projection import BASKET, features, rate, spaced
from .run_city_regime import _verified

PROTOCOL = (
    ROOT / "docs/analysis/six-month/CITY_PROJECTION_SURPRISE_PROTOCOL_20261213.md"
)
PROTOCOL_SHA = "628f8b7a44becc3dd5e985f4dc65401488f5c28cb9b4a5c5944f8814dac53475"
PARENT = OUTPUT_ROOT / "city-monthly-projection-20261213-v1.json"
PARENT_SHA = "46e4685b0ce75aae6fe9179d3ab52b27547b883068dacdfb53ff6422e670e069"
ORDER = ("shock", "shallow", "trailing")


def evidence(
    cal: Calendar, ref: Calendar, month: date, at: date, fits: dict, cities: list[str]
) -> dict:
    result: dict[str, list] = {k: [] for k in cities}
    for offset in (-2, -1, 0):
        j = add_months(month, offset)
        prev = add_months(j, -1)
        key = str(prev)[:7] + "/1"
        if prev < date(2013, 1, 1) or fits[key] is None:
            return {}
        model = fits[key]
        history = [add_months(j, i) for i in range(-12, 0)]
        issued = ref[prev][0]
        if (
            str(add_months(j, -2)) != model["end"]
            or model["ready"] >= str(issued)
            or not issued < min(cal[j][0], ref[j][0])
            or max(cal[j][0], ref[j][0]) > at
            or any(cal[i][0] > issued for i in history)
        ):
            raise ValueError("unavailable one-step input")
        common = np.array(model["context"])
        own = np.array([[rate(cal[i][1][k]) for i in history] for k in cities])
        expected = float(features(common) @ model["market"][0])
        deviations = features(own - common) @ model["local"][0]
        market = mean(rate(ref[j][1][k]) for k in BASKET) - expected
        for k, local in zip(cities, deviations, strict=True):
            actual = rate(cal[j][1][k])
            result[k].append([actual, actual - expected - float(local), market])
    return result


def decide(f: dict, rows: list | None) -> dict:
    x = f["B"]
    if not rows or direction(x) >= 0:
        return forecast(f, (False, False, False), innovations=rows)
    _, delta, common = zip(*rows, strict=True)
    persistent = all(direction(v) > 0 for v in delta)
    strong = persistent and sum(delta) > -50 * log1p(x / 100)
    return forecast(
        f, (strong and direction(sum(common)) > 0, strong, persistent), innovations=rows
    )


def ranking(scores: list[float], actual: list[bool]) -> tuple[float, int, float]:
    n = len(scores)
    cutoff = sorted(scores, reverse=True)[min(n, 5) - 1]
    high = sum(direction(x - cutoff) > 0 for x in scores)
    tied = sum(direction(x - cutoff) == 0 for x in scores)
    share = (min(n, 5) - high) / tied
    hits = 0.0
    pairs = 0
    wins = 0.0
    down = [s for s, y in zip(scores, actual, strict=True) if not y]
    for v, y in zip(scores, actual, strict=True):
        if y:
            side = direction(v - cutoff)
            hits += share if not side else int(side > 0)
            pairs += len(down)
            wins += sum(0.5 + 0.5 * direction(v - x) for x in down)
    return hits, pairs, wins


def evaluate(rows: list[dict], omit: tuple[str, ...] = ()) -> dict:
    all_cells = []
    visible = budget = 0
    stats: dict[str, list] = {k: [] for k in ORDER}
    for w in rows:
        cells = [
            c for k, c in w["cities"].items() if k not in omit and c["innovations"]
        ]
        all_cells.extend(cells)
        pool = [c for c in cells if c["forecast_sign"]["X"] < 0]
        if not pool:
            continue
        actual = [c["observed_sign"] > 0 for c in pool]
        visible += sum(actual)
        budget += min(5, len(pool))
        for name, values in zip(
            ORDER,
            (
                [sum(r[1] for r in c["innovations"]) for c in pool],
                [c["forecast_pct"]["X"] for c in pool],
                [sum(r[0] for r in c["innovations"]) for c in pool],
            ),
            strict=True,
        ):
            stats[name].append(ranking(values, actual))
    ranks = {}
    for name, events in stats.items():
        hits = sum(x for x, _, _ in events)
        auc = [z / y for _, y, z in events if y]
        ranks[name] = {
            "hits": hits,
            "false": budget - hits,
            "paired_months": len(auc),
            "auc": mean(auc) if auc else None,
        }
    return {
        "missed": visible,
        "budget": budget,
        "ranks": ranks,
        "changes": {k: paired(all_cells, k, "X") for k in "BMN"},
    }


def focus(ws: list[dict]) -> dict:
    return {
        "active": evaluate(ws),
        "weak_market": evaluate(ws[-52:-4]),
        "last_five": evaluate(ws[-5:]),
        "earlier": evaluate(ws[:-5]),
        "spaced": spaced(ws),
        "without_beijing": evaluate(ws, ("北京",)),
        "without_primary": evaluate(ws, tuple(TRAIN_CITIES)),
    }


def build() -> dict:
    source = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in source["code_sha256"].items():
        _verified(ROOT / file, h)
    _, ref, *_ = load_inputs()

    def rule(cal: Calendar, w: dict, _data: dict) -> dict:
        at = date.fromisoformat(w["issued_on"])
        m = date.fromisoformat(w["reference_month"] + "-01")
        panel = evidence(cal, ref, m, at, source["fits"], list(w["cities"]))
        return {
            k: decide(c["forecast_pct"], panel.get(k)) for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_projection_surprise", rule, focus)
    doc["code_sha256"].update(source["code_sha256"])
    doc["inputs"][PARENT.name] = PARENT_SHA
    checks = doc["checks"]
    group = doc["joint"]["initial"]["focus"]
    for name in ("earlier", "without_beijing"):
        checks[name] = group[name]["changes"]["B"]["net"] > 0
    checks["spaced"] = group["spaced"]["net"] > 0
    alerts = all(
        r["shock"]["hits"] > max(r["shallow"]["hits"], r["trailing"]["hits"]) + 1e-10
        for g in doc["joint"].values()
        for r in [g["focus"][j]["ranks"] for j in ("earlier", "weak_market")]
    )
    return {**doc, "passed": all(checks.values()), "alert_passed": alerts}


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
