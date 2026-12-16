"""Learn when to undo a revision using only matured out-of-panel reversals."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from math import fsum, prod

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_early_cross_source import CSV, PEERS, decode
from .city_five_panels import load_inputs
from .run_city_early_cross import extend
from .run_city_regime import _verified
from .run_city_repeat_warning import path
from .run_city_revision_exit import acceptable, report, summarize

PARENT = OUTPUT_ROOT / "city-revision-dissent-20261213-v1.json"
PARENT_SHA = "b81ed0815239374d8ef0e6a66672fa1bb0037381b3c01ea2d3201d06779c6bd2"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REVISION_LEARNING_PROTOCOL_20261213.md"
PROTOCOL_SHA = "43a182c339c08acc7520dd00b19ea4aef51971148eff408bbd3e411db9949b31"
DONORS = frozenset(("replication", "fresh", "wide"))


@dataclass(frozen=True)
class Example:
    group: str
    origin: str
    ready: str
    side: int
    x: tuple[float, ...]
    truth: int


def squash(x: float) -> float:
    return x / (1 + abs(x))


def inputs(c: dict, net: tuple[int, int]) -> tuple[float, ...]:
    p = c["forecast_pct"]
    d = direction(p["N"])
    ticks = c["ticks"][-3:]
    return (
        1.0,
        squash(abs(p["N"])),
        squash(abs(p["I"])),
        squash(d * (ticks[-1] - 1000) / 10),
        squash(d * (prod(ticks) - 10**9) / 10**7),
        d * net[0] / 13,
        d * net[1] / 13,
    )


def breadth(history: Calendar, w: dict) -> tuple[int, int]:
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    ticks = [path(history, k, m, at, 3) for k in PEERS]
    if (
        history[m][0] != at
        or not all(ticks)
        or not w["origin"] < w["issued_on"] < w["label_ready"]
    ):
        raise ValueError("invalid revision clock")
    return sum(direction(v[-1] - 1000) for v in ticks), sum(
        direction(prod(v) - 10**9) for v in ticks
    )


def archive(parent: dict, history: Calendar) -> tuple[dict, dict, list[Example]]:
    proxy = parent["publication_proxy"]
    groups = {k: name for name, p in proxy.items() for k in p["windows"][0]["cities"]}
    if len(groups) != 52 or sum(g in DONORS for g in groups.values()) != 36:
        raise ValueError("changed donor membership")
    examples = []
    seen = set()
    signals = {}
    for name, p in {**proxy, "extra": parent["extra"]}.items():
        for w in p["windows"]:
            net = breadth(history, w)
            for k, c in w["cities"].items():
                key = (w["origin"], k)
                group = groups[k]
                if key in seen or name not in ("extra", group):
                    raise ValueError("duplicate or misassigned observation")
                seen.add(key)
                if not c["flip"]:
                    continue
                x = inputs(c, net)
                signals[key] = x
                if group in DONORS:
                    examples.append(
                        Example(
                            group,
                            w["origin"],
                            w["label_ready"],
                            c["forecast_sign"]["N"],
                            x,
                            c["observed_sign"],
                        )
                    )
    return groups, signals, examples


def logistic(x: np.ndarray, y: np.ndarray, weights: np.ndarray) -> np.ndarray:
    beta = np.zeros(x.shape[1])
    eye = np.eye(len(beta))
    for _ in range(40):
        prob = 1 / (1 + np.exp(-(x @ beta)))
        grad = x.T @ (weights * (prob - y)) + beta
        if np.max(np.abs(grad)) < 1e-10:
            return beta
        curvature = weights * prob * (1 - prob)
        beta -= np.linalg.solve(eye + x.T @ (curvature[:, None] * x), grad)
    raise ArithmeticError("revision model did not converge")


def fit(examples: list[Example], group: str, issued: str, side: int, mode: str) -> dict:
    training = [
        r
        for r in examples
        if r.group in DONORS
        and r.group != group
        and r.ready < issued
        and (mode == "M" or side == r.side)
        and r.truth
    ]
    counts = Counter(r.origin for r in training)
    y = np.array([float(r.side == r.truth) for r in training])
    info = {
        "rows": len(training),
        "months": len(counts),
        "latest": max((r.ready for r in training), default=None),
        "correct": int(y.sum()),
        "beta": None,
    }
    if len(counts) < 12 or y.min() == y.max():
        return info
    x = np.array([r.x for r in training])
    if mode == "A":
        x = x[:, :1]
    wt = np.array([1.0 if mode == "W" else 1 / counts[r.origin] for r in training])
    info["beta"] = logistic(x, y, wt).tolist()
    return info


def call(c: dict, x: tuple[float, ...], models: dict) -> dict:
    p = c["forecast_pct"]
    pct = {j: p[j] for j in "IN"}
    prob = {}
    for mode in "BMAW":
        b = models[mode]["beta"] if x else None
        z = fsum(a * v for a, v in zip(x[: len(b)], b, strict=True)) if b else None
        prob[mode] = float(1 / (1 + np.exp(-z))) if z is not None else None
        pct[mode] = p["I"] if z is not None and z < -1e-12 else p["N"]
    pct["H"] = p["N"] / 2 if pct["B"] != p["N"] else p["N"]
    return {
        **c,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
        "features": x,
        "prob": prob,
    }


def diagnostics(ws: list[dict]) -> dict:
    out = {}
    for side in (-1, 1):
        cs = [
            c
            for w in ws
            for c in w["cities"].values()
            if c["flip"] and c["forecast_sign"]["N"] == side
        ]
        common = [
            c for c in cs if c["observed_sign"] and None not in c["prob"].values()
        ]
        changed = [c for c in cs if c["forecast_sign"]["N"] != c["forecast_sign"]["B"]]
        out[str(side)] = {
            "flips": len(cs),
            "common": len(common),
            "gained": sum(c["observed_sign"] == -side for c in changed),
            "lost": sum(c["observed_sign"] == side for c in changed),
            "brier": {
                j: fsum(
                    (c["prob"][j] - int(c["observed_sign"] == side)) ** 2
                    for c in common
                )
                / len(common)
                if common
                else None
                for j in "BMAW"
            },
        }
    return out


def evaluate(parent: dict, history: Calendar) -> dict:
    groups, signals, examples = archive(parent, history)
    fits: dict = {}

    def window(w: dict) -> dict:
        cells = {}
        for k, c in w["cities"].items():
            group = groups[k] if groups[k] in DONORS else "out"
            x = signals.get((w["origin"], k), ())
            models = {}
            if x:
                side = c["forecast_sign"]["N"]
                key = f"{group}:{w['issued_on']}:{side}"
                if key not in fits:
                    fits[key] = {
                        j: fit(examples, group, w["issued_on"], side, j) for j in "BMAW"
                    }
                models = fits[key]
            cells[k] = call(c, x, models)
        return {**w, "cities": cells}

    proxy = {}
    for name, p in parent["publication_proxy"].items():
        ws = [window(w) for w in p["windows"]]
        proxy[name] = {"windows": ws, "diagnostics": diagnostics(ws), **report(ws)}
    ws = [window(w) for w in parent["extra"]["windows"]]
    extra: dict = {
        "windows": ws,
        "diagnostics": diagnostics(ws),
        "main": summarize(ws[:9]),
        "bridge": summarize(ws[9:]),
        "full": summarize(ws),
    }
    common = []
    for group in zip(*(p["windows"][-156:] for p in proxy.values()), strict=True):
        cities = {k: c for w in group for k, c in w["cities"].items()}
        if len(cities) != 52 or len({w["origin"] for w in group}) != 1:
            raise ValueError("unmatched groups")
        common.append({"origin": group[0]["origin"], "cities": cities})
    joint = report(common)
    checks = {
        name + "_" + period: acceptable(g[period], period == "all")
        for name, g in (
            ("primary", proxy["primary"]),
            ("external", proxy["external"]),
            ("joint", joint),
        )
        for period in ("all", "recent", "weak_years")
    }
    for s in ("main", "bridge", "full"):
        checks[s] = acceptable(extra[s], False)
    checks["drop_two"] = joint["all"]["drop_two"] > 0
    checks["blocks"] = all(
        v["B"]["hit_delta_pp"][0] > 0 for v in joint["all"]["intervals"].values()
    )
    scores = joint["all"]["scores"]
    checks["beats_pooled"] = (
        scores["B"]["hits"] > scores["M"]["hits"]
        and scores["B"]["mae_pp"] <= scores["M"]["mae_pp"]
    )
    return {
        "publication_proxy": proxy,
        "joint": joint,
        "extra": extra,
        "checks": checks,
        "passed": all(checks.values()),
        "fits": fits,
        "groups": groups,
        "diagnostics": diagnostics(common),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _, ref, panels, _, _ = load_inputs()
    history = extend(decode(_verified(CSV, parent["early_csv_sha256"])), ref, panels)
    file = "scripts/analysis/run_city_revision_learning.py"
    return {
        **parent,
        "kind": "city_revision_learning_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        **evaluate(parent, history),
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
