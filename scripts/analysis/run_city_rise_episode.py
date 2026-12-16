"""Audit repeated discoveries of the same overlapping six-month outcome."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_direction import direction
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_two_speed import MAIN, ORDER, signals

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_RISE_EPISODE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "71df5d254376c47676283c316b253a372109518bbf05f4cd2888ab33afd6cc3d"
PARENT = OUTPUT_ROOT / "city-two-speed-20261213-v1.json"
PARENT_SHA = "8dba08ec50305d55452121e019ef69332f5533280cb1763d12d58af630219bea"


def orderings(w: dict) -> dict:
    # Construct only the pre-outcome inputs, never expose labels to the scheduler.
    pool = {
        k: {"speeds": c["speeds"], "forecast_pct": {"X": c["forecast_pct"]["X"]}}
        for k, c in w["cities"].items()
        if c["forecast_sign"]["X"] < 0
    }
    tie = {k: sha256((w["origin"] + "|" + k).encode()).digest() for k in pool}

    def ranked(values: list[float]) -> list[str]:
        pairs = sorted(zip(pool, values, strict=True), key=lambda p: -p[1])
        out = []
        start = 0
        while start < len(pairs):
            end = start + 1
            while end < len(pairs) and direction(pairs[start][1] - pairs[end][1]) == 0:
                end += 1
            out.extend(sorted((k for k, _ in pairs[start:end]), key=tie.__getitem__))
            start = end
        return out

    return {key: ranked(v) for key, v in signals(list(pool.values())).items()}


def schedule(lists: list[list[str]], gap: int) -> list[list[str]]:
    last: dict[str, int] = {}
    result = []
    for i, ranking in enumerate(lists):
        picks = [k for k in ranking if k not in last or i - last[k] >= gap][:5]
        for k in picks:
            last[k] = i
        result.append(picks)
    return result


def events(ws: list[dict]) -> list[tuple[str, list[int]]]:
    groups: dict[str, list[list[int]]] = {}
    for i, w in enumerate(ws):
        for k, c in w["cities"].items():
            if c["forecast_sign"]["X"] < 0 < c["observed_sign"]:
                city = groups.setdefault(k, [])
                if not city or i - city[-1][-1] >= 6:
                    city.append([])
                city[-1].append(i)
    return [(k, g) for k, city in groups.items() for g in city]


def score(groups: list[tuple[str, list[int]]], picks: list[list[str]]) -> dict:
    def subset(rows: list[tuple[str, list[int]]]) -> dict:
        counts = [sum(k in picks[i] for i in ix) for k, ix in rows]
        return {
            "events": len(rows),
            "first": sum(k in picks[ix[0]] for k, ix in rows),
            "any": sum(v > 0 for v in counts),
            "missed_months": sum(len(ix) for _, ix in rows),
            "hits": sum(counts),
            "repeats": sum(max(v - 1, 0) for v in counts),
        }

    all_events = subset(groups)
    n = sum(map(len, picks))
    return {
        "budget": n,
        "false": n - all_events["hits"],
        "all": all_events,
        "early": subset([g for g in groups if g[1][0] < 95]),
        "weak": subset([g for g in groups if 95 <= g[1][0] < 143]),
        "last": subset([g for g in groups if g[1][0] >= 142]),
        "primary": subset([g for g in groups if g[0] in TRAIN_CITIES]),
        "external": subset(
            [g for g in groups if g[0] in MAIN and g[0] not in TRAIN_CITIES]
        ),
        "other": subset([g for g in groups if g[0] not in MAIN]),
    }


def evaluate(ws: list[dict]) -> dict:
    if len(ws) != 147 or any(
        w["origin"] != str(add_months(date(2014, 2, 12), i)) for i, w in enumerate(ws)
    ):
        raise ValueError("unexpected origin calendar")
    orders = [orderings(w) for w in ws]
    selected = {
        policy: {k: schedule([o[k] for o in orders], gap) for k in ORDER}
        for policy, gap in (("normal", 1), ("cooldown", 6))
    }
    groups = events(ws)
    scores = {
        policy: {k: score(groups, v) for k, v in picks.items()}
        for policy, picks in selected.items()
    }
    checks = {}
    for policy, period in (("normal", "all"), ("normal", "weak"), ("cooldown", "all")):
        result = scores[policy]
        main = result["mix"][period]
        for key in ("shallow", "short"):
            base = result[key][period]
            checks[f"{policy}_{period}_{key}"] = main["first"] >= base["first"] + int(
                policy == "normal"
            ) and (policy == "cooldown" or main["any"] >= base["any"])
    return {
        "scores": scores,
        "selected": selected,
        "events": groups,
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
    script = "scripts/analysis/run_city_rise_episode.py"
    code[script] = sha256((ROOT / script).read_bytes()).hexdigest()
    results = {
        stage: evaluate(join(parent["publication_proxy"], stage)[-147:])
        for stage in ("initial", "revision")
    }
    return {
        "kind": "city_rise_episode_v1",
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
