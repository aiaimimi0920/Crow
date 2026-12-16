"""Hold monthly review capacity fixed and rotate the cities reviewed."""

from __future__ import annotations

import argparse
import json
import random
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_rise_episode import PARENT as PRICES
from .run_city_rise_episode import PARENT_SHA as PRICES_SHA
from .run_city_rise_episode import events, orderings, score
from .run_city_two_speed import ORDER

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REVIEW_ROTATION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "1bc2fef4008400aace23f880e13ef41bf03d73527bc504b05c9adbaa93dc8b6c"
PARENT = OUTPUT_ROOT / "city-rise-episode-20261213-v1.json"
PARENT_SHA = "ed079d8e1799700ddc5648619a67ab4fa41687a8b38c134091501aedfdc23d1b"


def rotate(lists: list[list[str]], cooldown: int) -> tuple[list[list[str]], int]:
    last: dict[str, int] = {}
    result = []
    repeated = 0
    for i, ranking in enumerate(lists):
        picks = sorted(ranking, key=lambda k: i - last.get(k, -6) <= cooldown)[:5]
        repeated += sum(i - last.get(k, -6) <= 5 for k in picks)
        for k in picks:
            last[k] = i
        result.append(picks)
    return result, repeated


def deltas(
    groups: list[tuple[str, list[int]]], a: list[list[str]], b: list[list[str]]
) -> np.ndarray:
    delta = np.zeros((len(a), 2), dtype=int)
    for k, g in groups:
        for sign, picks in ((1, a), (-1, b)):
            delta[g[0], 0] += sign * int(any(k in picks[i] for i in g))
            delta[g[0], 1] += sign * int(k in picks[g[0]])
    return delta


def compare(
    ws: list[dict],
    groups: list[tuple[str, list[int]]],
    a: list[list[str]],
    b: list[list[str]],
) -> dict:
    diff = deltas(groups, a, b)
    years = np.array([w["origin"][:4] for w in ws])
    omit = {y: diff[years != y].sum(0).tolist() for y in sorted(set(years))}
    n = len(ws)
    intervals = {}
    for block in (12, 24):
        rng = random.Random(20261212)
        starts = np.array(
            [[rng.randrange(n) for _ in range(0, n, block)] for _ in range(4000)]
        )
        ix = ((starts[:, :, None] + np.arange(block)) % n).reshape(4000, -1)[:, :n]
        bounds = np.quantile(diff[ix].sum(1), [0.025, 0.975], axis=0).T
        intervals[str(block)] = {"any": bounds[0].tolist(), "first": bounds[1].tolist()}
    return {"net": diff.sum(0).tolist(), "omit_year": omit, "intervals": intervals}


def evaluate(ws: list[dict], prior: dict) -> dict:
    orders = [orderings(w) for w in ws]
    for w, o in zip(ws, orders, strict=True):
        o["hash"] = sorted(
            o["short"], key=lambda k: sha256((w["origin"] + "|" + k).encode()).digest()
        )
    picks: dict[str, list] = {}
    repeats = {}
    for key in (*ORDER, "hash"):
        lists = [o[key] for o in orders]
        for gap in (0, 1, 5):
            name = key + str(gap)
            rows, count = rotate(lists, gap)
            if any(
                len(v) != min(5, len(o["short"])) or len(set(v)) != len(v)
                for v, o in zip(rows, orders, strict=True)
            ):
                raise ValueError("unmatched capacity")
            if gap == 0 and key in ORDER and rows != prior["selected"]["normal"][key]:
                raise ValueError("changed original schedule")
            picks[name] = rows
            repeats[name] = count
    groups = events(ws)
    scores = {
        name: {**score(groups, rows), "repeat_alerts": repeats[name]}
        for name, rows in picks.items()
    }
    checks = {"price": scores["short5"]["all"]["any"] > scores["hash5"]["all"]["any"]}
    paired = {}
    for base in ("short0", "shallow0"):
        result = compare(ws, groups, picks["short5"], picks[base])
        paired[base] = result
        for period in ("all", "weak", "primary", "external", "other"):
            a, b = scores["short5"][period], scores[base][period]
            strict = period in ("all", "weak")
            checks[base + "_" + period] = a["any"] >= b["any"] + int(strict) and (
                not strict or a["first"] >= b["first"]
            )
        checks[base + "_years"] = min(v[0] for v in result["omit_year"].values()) > 0
        checks[base + "_blocks"] = (
            min(v["any"][0] for v in result["intervals"].values()) > 0
        )
    return {
        "scores": scores,
        "selected": picks,
        "paired": paired,
        "checks": checks,
        "passed": all(checks.values()),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    code = parent["code_sha256"].copy()
    for file, h in code.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    proxy = json.loads(_verified(PRICES, PRICES_SHA))["publication_proxy"]
    script = "scripts/analysis/run_city_review_rotation.py"
    code[script] = sha256((ROOT / script).read_bytes()).hexdigest()
    results = {
        stage: evaluate(join(proxy, stage)[-147:], parent["results"][stage])
        for stage in ("initial", "revision")
    }
    return {
        "kind": "city_review_rotation_v1",
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": code,
        "protocol_sha256": PROTOCOL_SHA,
        "results": results,
        "verified_forecast_accuracy": parent["verified_forecast_accuracy"],
        "historical_vintage_verified": parent["historical_vintage_verified"],
        "alert_passed": all(v["passed"] for v in results.values()),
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
