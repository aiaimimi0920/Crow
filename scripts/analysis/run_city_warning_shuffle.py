"""Sensitivity of reversal vetoes to the assignment of cities to panels."""

from __future__ import annotations

import argparse
import json
import random
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_liquidity import focus as overview
from .run_city_regime import _verified
from .run_city_repeat_warning import effect
from .run_city_warning_echo import Key, clock, index

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_WARNING_SHUFFLE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "3cd3efd140514038219384860602dce67b069d1ed27f53ff9c2cc7e6f87fef0a"
PARENT = OUTPUT_ROOT / "city-warning-break-20261213-v1.json"
PARENT_SHA = "14be4f994f604f1561f68e714966e4564640f11eb7e1297c2202a14d123786c4"
MODES = ("parent", "two", "consensus", "both")
SIZES = (4, 12, 8, 8, 20)
SEED = 20261212
ROUNDS = 4000


def assignments(n: int) -> np.ndarray:
    rng = random.Random(SEED)
    ids = list(range(sum(SIZES)))
    draws = [ids]
    for _ in range(n):
        order = ids.copy()
        rng.shuffle(order)
        draws.append(order)
    return np.asarray(draws)


def votes(
    order: np.ndarray, warnings: np.ndarray, calls: np.ndarray, side: int
) -> np.ndarray:
    clusters = np.split(order, np.cumsum(SIZES)[:-1], axis=1)
    groups = np.empty_like(order)
    rows = np.arange(len(order))[:, None]
    ev = []
    mv = []
    for i, group in enumerate(clusters):
        groups[rows, group] = i
        ev.append((warnings[group] == side).any(axis=1))
        mv.append(2 * (calls[group] == -side).sum(axis=1) > SIZES[i])

    def sparse(v: list[np.ndarray]) -> np.ndarray:
        flags = np.column_stack(v)
        return flags.sum(axis=1)[:, None] - flags[rows, groups] < 2

    return sparse(ev) & sparse(mv)


def choice(alert: dict, v: np.ndarray) -> dict:
    side = alert["side"]
    free = any(side * (x - 1000) >= 0 for x in alert["ticks"][-2:])
    if (
        len(alert["ticks"]) != 3
        or bool(v[0]) != alert["parent"]
        or (free and bool(v[0])) != alert["two"]
    ):
        raise ValueError("changed original assignment")
    count = int(v[1:].sum())
    majority = count * 2 > len(v) - 1
    return {
        "side": side,
        "parent": bool(v[0]),
        "two": alert["two"],
        "free": free,
        "count": count,
        "consensus": majority,
        "both": free and majority,
    }


def propose(groups: dict, cities: list[str], order: np.ndarray) -> dict:
    if len(groups) == 1:
        return {}
    if tuple(map(len, groups.values())) != SIZES:
        raise ValueError("panel sizes")
    cells = [(k, c) for g in groups.values() for k, c in g.items()]
    if [k for k, c in cells] != cities:
        raise ValueError("city order")
    warns = np.array([c["warning"]["side"] if c["warning"] else 0 for k, c in cells])
    calls = np.array([c["forecast_sign"]["N"] for k, c in cells])
    result = {}
    for s in (-1, 1):
        active = np.flatnonzero(warns == s)
        if not len(active):
            continue
        support = votes(order, warns, calls, s)
        for i in active:
            k, c = cells[i]
            v = support[:, i].copy()
            result[k] = (choice(c["warning"], v), v)
    return result


def summarize(net: np.ndarray, err: np.ndarray) -> dict:
    alt = net[1:]
    return {
        "net": int(net[0]),
        "lower": int((alt < net[0]).sum()),
        "equal": int((alt == net[0]).sum()),
        "positive": int((alt > 0).sum()),
        "joint": int(((alt > 0) & (err[1:] <= 0)).sum()),
        "mean": float(alt.mean()),
        "range": [int(alt.min()), int(alt.max())],
        "mean_mae_delta_pp": float(err[1:].mean()),
        "mae_delta_pp": float(err[0]),
    }


def audit(ws: list[dict], draws: dict) -> dict:
    nets = np.zeros((2, ROUNDS + 1), dtype=int)
    err = np.zeros_like(nets, dtype=float)
    for w in ws:
        for k, c in w["cities"].items():
            info = c["warning"]
            if not info:
                continue
            v = draws.pop((clock(w), k))
            n, y = c["forecast_pct"]["N"], c["observed_pct"]
            r = 2 if info["free"] else 1
            nets[:r] += v * (info["side"] * c["observed_sign"])
            err[:r] += v * (abs(y + n / 2) - abs(y - n))
    return {
        m: summarize(nets[i], err[i] / sum(len(w["cities"]) for w in ws))
        for i, m in enumerate(("parent", "two"))
    }


def decide(f: dict, old: dict, info: dict | None) -> dict:
    flags = info or {}
    prior = old["forecast_pct"]
    changed = prior["N"] != prior["X"]
    if prior["X"] != f["B"] or (info and changed):
        raise ValueError("changed base")
    out = forecast(
        f,
        (
            changed or flags.get("both", False),
            changed or flags.get("consensus", False),
            changed,
        ),
        warning=info,
    )
    if any(out["forecast_pct"][k] != prior[k] for k in "UQTDZXN"):
        raise ValueError("changed original forecast")
    return out


def compare(ws: list[dict]) -> dict:
    return {
        mode: effect([c for w in ws for c in w["cities"].values()], mode)
        for mode in MODES
    }


def focus(ws: list[dict]) -> dict:
    rows = [c for w in ws for c in w["cities"].values()]
    return {
        **overview(ws),
        "warnings": compare(ws),
        "weak_years": compare([w for w in ws if "2022" <= w["origin"][:4] <= "2025"]),
        "by_side": {
            str(s): {
                m: effect([c for c in rows if c["observed_sign"] == s], m)
                for m in MODES
            }
            for s in (-1, 1)
        },
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)

    prior = index(parent["publication_proxy"])
    first = next(v for v in prior.values() if len(v) == 5)
    cities = [k for group in first.values() for k in group]
    order = assignments(ROUNDS)
    draws: dict[tuple[Key, str], np.ndarray] = {}
    planned = {}
    for key, groups in prior.items():
        changes = propose(groups, cities, order)
        for k, (info, v) in changes.items():
            draws[key, k] = v
        for g in groups.values():
            for k, c in g.items():
                planned[key, k] = (c, changes[k][0] if k in changes else None)

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        result = {}
        for k, c in w["cities"].items():
            old, flag = planned.pop((clock(w), k))
            result[k] = decide(c["forecast_pct"], old, flag)
        return result

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_warning_shuffle", rule, focus)
    if planned:
        raise ValueError("unmatched prior predictions")
    result["design"] = {
        "cities": cities,
        "sizes": SIZES,
        "seed": SEED,
        "rounds": ROUNDS,
    }
    events(result)
    for field in ("inputs", "code_sha256"):
        result[field].update(parent[field])
    result["inputs"][PARENT.name] = PARENT_SHA
    for field in (
        "deposit_available_at",
        "saving_first_available_at",
        "inventory_available_at",
        "credit_first_available_day",
    ):
        result[field] = parent[field]
    for stage, g in result["joint"].items():
        f = g["focus"]
        result["checks"][stage + "_outside_two"] = f["outside_two"]["net"] > 0
        result["checks"][stage + "_weak_years"] = f["weak_years"]["both"]["net"] >= 0
        gains = f["warnings"]

        checks = result["checks"]

        checks[stage + "_control"] = (
            gains["both"]["net"] >= gains["consensus"]["net"]
            and gains["both"]["mae_delta_pp"] <= gains["consensus"]["mae_delta_pp"]
        )
        rows = [
            p[stage]["windows"][-156:] for p in result["publication_proxy"].values()
        ]
        f["shuffle"] = audit([w for group in rows for w in group], draws)
        for k, stats in f["shuffle"].items():
            if stats["net"] != gains[k]["net"]:
                raise ValueError("original score mismatch")
        for name in ("primary", "external"):
            panel = result["publication_proxy"][name][stage]
            panel["warnings"] = compare(panel["windows"])
    if draws:
        raise ValueError("unscored shuffle")
    return gates(result)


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
