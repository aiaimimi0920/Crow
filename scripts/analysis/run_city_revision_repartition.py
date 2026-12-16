"""Refit upside decisions under repeated whole-city regrouping and donor omission."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from hashlib import sha256
from math import fsum
from random import Random

from src.analysis.six_month.__main__ import ROOT, safe_output

from .city_direction import direction
from .run_city_revision_isolation import Peers, replay
from .run_city_revision_isolation import decide as previous
from .run_city_revision_learning import DONORS, Example, fit

PROTOCOL = (
    ROOT / "docs/analysis/six-month/CITY_REVISION_REPARTITION_PROTOCOL_20261213.md"
)
PROTOCOL_SHA = "bd49ff19b3a20a37a11d9c3df0b0dbdd1a746e40c87d04d28667d60feb978101"
SEED = 20261213
TRIALS = 256


def decide(c: dict, peers: Peers) -> dict:
    prior = previous(c, peers)
    p = prior["forecast_pct"]
    n = p["N"]
    pct = {"I": p["I"], "N": n, "W": p["B"] if n < 0 else n}
    for key in "BMH":
        pct[key] = p[key] if n > 0 else n
    pct["A"] = p["W"] if n > 0 else n
    return {
        **prior,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def partitions(names: list[str], rounds: int) -> list[dict[str, frozenset[str]]]:
    if len(set(names)) != len(names) or len(names) != 36:
        raise ValueError("expected 36 distinct donors")
    rng = Random(SEED)
    parts = []
    all_cities = frozenset(names)
    for _ in range(rounds):
        v = sorted(names)
        rng.shuffle(v)
        one = {}
        for group in (v[:8], v[8:16], v[16:]):
            pool = all_cities.difference(group)
            one.update(dict.fromkeys(group, pool))
        parts.append(one)
    return parts


def data(doc: dict) -> tuple[dict, dict, list]:
    signals: dict = {}
    observations: dict = {}
    targets = []
    for panel, p in {**doc["publication_proxy"], "extra": doc["extra"]}.items():
        for w in p["windows"]:
            t = w["origin"]
            for k, c in w["cities"].items():
                s = c["forecast_sign"]
                donor = doc["groups"][k] in DONORS
                if donor:
                    signals.setdefault(t, {})[k] = (s["I"], s["N"])
                if (s["I"], s["N"]) != (-1, 1):
                    continue
                if donor:
                    observations.setdefault(k, []).append(
                        Example(
                            "wide",
                            t,
                            w["label_ready"],
                            1,
                            tuple(c["features"]),
                            c["observed_sign"],
                        )
                    )
                if t >= "2013-05":
                    targets.append((panel, k, t, w["issued_on"], c))
    return signals, observations, targets


def trial(
    signals: dict,
    observations: dict,
    targets: list,
    pools: dict[str, frozenset[str]],
    n: int,
    frequency: Counter[str],
    fixed: bool = False,
) -> dict:
    annual: Counter[str] = Counter()
    gains = []
    errors = []
    fits = {}
    for panel, k, t, at, c in targets:
        pool = pools[k]
        if k in pool:
            raise ValueError("own city in donor pool")
        peers = signals[t]
        isolated = all(peers[j] != (-1, 1) for j in pool) and sum(
            peers[j][1] == -1 for j in pool
        ) * 2 > len(pool)
        active = False
        if isolated:
            if (pool, at) not in fits:
                rows = [r for j in sorted(pool) for r in observations.get(j, [])]
                fits[pool, at] = fit(rows, "out", at, 1, "B")["beta"]
            beta = fits[pool, at]
            active = (
                beta is not None
                and fsum(x * b for x, b in zip(c["features"], beta, strict=True))
                < -1e-12
            )
        if fixed and active != (c["forecast_sign"]["B"] < 0):
            raise ValueError("original split does not reproduce")
        if not active:
            continue
        frequency[t + ":" + k] += 1
        delta = -c["observed_sign"]
        annual[t[:4]] += delta
        gains.append(delta)
        p = c["forecast_pct"]
        y = c["observed_pct"]
        errors.append(abs(p["I"] - y) - abs(p["N"] - y))
    return {
        "gained": gains.count(1),
        "lost": gains.count(-1),
        "net": sum(gains),
        "drop_two": sum(gains) - sum(sorted([0, 0, *annual.values()])[-2:]),
        "mae_delta_pp": fsum(errors) / n,
        "fits": len(fits),
    }


def stress(doc: dict) -> dict:
    signals, observations, targets = data(doc)
    groups = doc["groups"]
    donors = sorted(k for k, g in groups.items() if g in DONORS)
    all_cities = frozenset(donors)
    ordinary = {
        k: frozenset(j for j in donors if groups[j] != g) for k, g in groups.items()
    }
    original = trial(signals, observations, targets, ordinary, 8112, Counter(), True)
    base = {k: all_cities for k in groups if k not in all_cities}
    freq: Counter[str] = Counter()
    splits = [
        trial(signals, observations, targets, {**base, **part}, 8112, freq)
        for part in partitions(donors, TRIALS)
    ]
    omitted = {}
    for panel in ("primary", "external"):
        calls = [row for row in targets if row[0] == panel]
        n = doc["publication_proxy"][panel]["all"]["n"]
        seen: Counter[str] = Counter()
        runs = {
            k: trial(
                signals,
                observations,
                calls,
                dict.fromkeys(base, all_cities.difference([k])),
                n,
                seen,
            )
            for k in donors
        }
        omitted[panel] = {"runs": runs, "frequency": dict(seen)}
    return {
        "original": original,
        "splits": splits,
        "frequency": dict(freq),
        "omitted": omitted,
        "stable": sum(
            v["drop_two"] > 0 and v["net"] > 0 and v["mae_delta_pp"] <= 0
            for v in splits
        ),
    }


def build() -> dict:
    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_revision_repartition", decide)
    a = stress(doc)
    doc["repartition"] = a
    doc["repartition_seed"] = SEED
    doc["checks"]["stable"] = 100 * a["stable"] >= 95 * TRIALS
    doc["checks"]["omissions"] = all(
        v["net"] >= 0 and v["mae_delta_pp"] <= 0
        for entry in a["omitted"].values()
        for v in entry["runs"].values()
    )
    doc["passed"] = all(doc["checks"].values())
    return doc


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
