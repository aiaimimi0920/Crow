"""Cross-city short and long momentum with a matched alert budget."""

from __future__ import annotations

import argparse
import json
import random
from datetime import date
from hashlib import sha256
from math import log
from statistics import mean

import numpy as np

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_projection_surprise import ranking
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_TWO_SPEED_PROTOCOL_20261213.md"
PROTOCOL_SHA = "5031dd726e79d94d3b0236d57378d6d863a6f3c52c39190eff25ad8feb1e4579"
RANK_FILE = "scripts/analysis/run_city_projection_surprise.py"
RANK_SHA = "be6f0109f524fad1258a5a20e8601f031221395efb95558f6e6c30660549c560"
MAIN = (
    "北京",
    "武汉",
    "温州",
    "宜昌",
    "天津",
    "沈阳",
    "青岛",
    "济南",
    "广州",
    "深圳",
    "福州",
    "厦门",
    "成都",
    "重庆",
    "西安",
    "长沙",
)
ORDER = ("mix", "shallow", "short", "annual", "split")


def decide(f: dict, values: list[float] | None) -> dict:
    if values is None:
        return forecast(f, (False, False, False), speeds=None)
    if len(values) != 12:
        raise ValueError("incomplete annual history")
    changes = [100 * log(v / 100) for v in values]
    short = sum(changes[-3:])
    prior = sum(changes[:-3])
    down = direction(f["B"]) < 0
    hot = down and direction(short) > 0
    return forecast(
        f,
        (hot and direction(prior) > 0, hot, down and direction(short + prior) > 0),
        speeds=[short, prior],
    )


def rule(cal: Calendar, w: dict, _unused: dict) -> dict:
    t = date.fromisoformat(w["origin"])
    if t < date(2014, 2, 12):
        return {k: decide(c["forecast_pct"], None) for k, c in w["cities"].items()}
    issued = date.fromisoformat(w["issued_on"])
    end = add_months(t.replace(day=1), -2 if t == issued else -1)
    history = [add_months(end, j) for j in range(-11, 1)]
    if (
        issued < t
        or str(end)[:7] != w["reference_month"]
        or any(cal[m][0] > issued for m in history)
    ):
        raise ValueError("unavailable price input")
    return {
        k: decide(c["forecast_pct"], [cal[m][1][k] for m in history])
        for k, c in w["cities"].items()
    }


def ranks(values: list[float]) -> list[int]:
    return [sum(direction(x - y) for y in values) for x in values]


def signals(pool: list[dict]) -> dict:
    short = [c["speeds"][0] for c in pool]
    prior = [c["speeds"][1] for c in pool]
    annual = [a + b for a, b in zip(short, prior, strict=True)]
    s = ranks(short)

    def mix(col: list[float]) -> list[int]:
        return [a + b for a, b in zip(s, ranks(col), strict=True)]

    return {
        "mix": mix(annual),
        "shallow": [c["forecast_pct"]["X"] for c in pool],
        "short": short,
        "annual": annual,
        "split": mix(prior),
    }


def month(w: dict, omit: tuple[str, ...]) -> dict:
    pool = [
        c
        for k, c in w["cities"].items()
        if k not in omit and c["forecast_sign"]["X"] < 0
    ]
    scores = signals(pool)
    actual = [c["observed_sign"] > 0 for c in pool]
    return {
        "budget": min(5, len(pool)),
        "missed": sum(actual),
        "scores": {
            k: ranking(v, actual) if pool else (0, 0, 0) for k, v in scores.items()
        },
    }


def intervals(rows: list[dict], block: int) -> dict:
    rng = random.Random(20261212)
    n = len(rows)
    starts = np.array(
        [[rng.randrange(n) for _ in range(0, n, block)] for _ in range(4000)]
    )
    indices = ((starts[:, :, None] + np.arange(block)) % n).reshape(4000, -1)[:, :n]
    result = {}
    for key in ("shallow", "short"):
        diff = np.array([r["scores"]["mix"][0] - r["scores"][key][0] for r in rows])
        result[key] = np.quantile(diff[indices].sum(axis=1), [0.025, 0.975]).tolist()
    return result


def summarize(rows: list[dict]) -> dict:
    budget = sum(r["budget"] for r in rows)
    stats = {}
    for key in ORDER:
        events = [r["scores"][key] for r in rows]
        hits = sum(x for x, _, _ in events)
        auc = [z / y for _, y, z in events if y]
        stats[key] = {
            "hits": hits,
            "false": budget - hits,
            "paired_months": len(auc),
            "auc": mean(auc) if auc else None,
        }
    return {
        "months": len(rows),
        "budget": budget,
        "missed": sum(r["missed"] for r in rows),
        "ranks": stats,
    }


def focus(ws: list[dict]) -> dict:
    active = ws[-147:]
    if (
        active[0]["origin"] != "2014-02-12"
        or not set(MAIN) <= active[0]["cities"].keys()
    ):
        raise ValueError("changed panel")
    rows = [month(w, ()) for w in active]
    cells = [c for w in active[-52:-4] for c in w["cities"].values()]
    return {
        "all": summarize(rows),
        "earlier": summarize(rows[:-5]),
        "weak": summarize(rows[-52:-4]),
        "early": summarize(rows[:-52]),
        "last": summarize(rows[-5:]),
        "without_pair": summarize([month(w, ("北京", "深圳")) for w in active]),
        "other": summarize([month(w, MAIN) for w in active]),
        "intervals": {str(n): intervals(rows, n) for n in (12, 24)},
        "weak_changes": {k: paired(cells, k, "X") for k in "BMN"},
        "months": {w["origin"]: r for w, r in zip(active, rows, strict=True)},
    }


def qualifies(g: dict) -> bool:
    for name in ("all", "earlier", "weak", "other"):
        ranks0 = g[name]["ranks"]
        diff = ranks0["mix"]["hits"] - max(
            ranks0[v]["hits"] for v in ("shallow", "short")
        )
        if direction(diff) < int(name != "other"):
            return False
    return all(v[0] > 0 for block in g["intervals"].values() for v in block.values())


def build() -> dict:
    _verified(ROOT / RANK_FILE, RANK_SHA)
    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_two_speed", rule, focus)
    doc["code_sha256"][RANK_FILE] = RANK_SHA
    return {
        **doc,
        "alert_passed": all(qualifies(g["focus"]) for g in doc["joint"].values()),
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
