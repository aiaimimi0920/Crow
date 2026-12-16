"""Separate side errors, opportunity ceilings and ranking quality after forecasts."""

from __future__ import annotations

from collections import Counter
from statistics import mean

from .city_direction import direction
from .city_paired_study import summarize
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_weekly_turnover import CITIES
from .run_city_cycle_stress import join
from .run_city_one_sided_market import PAIRS


def pairs(rows: list[dict], policy: str) -> dict:
    monthly = []
    for w in rows:
        scored = [
            c for c in w["cities"].values() if c["ranks"] and c["forecast_sign"]["Z"]
        ]
        up = [c["ranks"][policy] for c in scored if c["observed_sign"] == 1]
        down = [c["ranks"][policy] for c in scored if c["observed_sign"] == -1]
        if up and down:
            count = len(up) * len(down)
            wins = sum(0.5 + direction(x - y) / 2 for x in up for y in down)
            monthly.append((wins, count))
    total = sum(n for _, n in monthly)
    return {
        "months": len(monthly),
        "pairs": total,
        "pooled": sum(x for x, _ in monthly) / total if total else None,
        "equal_month": mean(x / n for x, n in monthly) if total else None,
    }


def attribution(rows: list[dict]) -> dict:
    paths: Counter[str] = Counter()
    restored: Counter[int] = Counter()
    ceiling = wrong_up = 0
    events = []
    for w in rows:
        missed = false = 0
        for c in w["cities"].values():
            truth = c["observed_sign"]
            if not truth:
                raise ValueError("review flat target for exchange bound")
            signs = c["forecast_sign"]
            if signs["Z"] < 0:
                if truth > 0:
                    missed += 1
                    paths[",".join(str(signs[k]) for k in "UQD")] += 1
                if signs["U"] > 0:
                    restored[truth] += 1
            if signs["Z"] > 0 and truth < 0:
                false += 1
        ceiling += min(missed, false)
        wrong_up += false
        if missed or false:
            events.append({"origin": w["origin"], "miss": missed, "false": false})
    return {
        "missed_up": sum(paths.values()),
        "paths": dict(paths),
        "false_up": wrong_up,
        "restore_u": {"gain": restored[1], "loss": restored[-1]},
        "swap_pairs": ceiling,
        "months": events,
    }


def summary(rows: list[dict]) -> dict:
    g = summarize(rows, PAIRS)
    groups: list[list] = [[] for _ in range(6)]
    for w in rows:
        groups[(int(w["origin"][5:7]) - 1) % 6].extend(w["cities"].values())
    cells = [c for group in groups for c in group]
    return {
        **g,
        "constant_hits": {
            str(s): sum(c["observed_sign"] == s for c in cells) for s in (-1, 1)
        },
        "errors": attribution(rows),
        "quality": {k: pairs(rows, k) for k in "BMN"},
        "phases": [paired(cs, "B", "D") for cs in groups],
        "phases_vs_z": [paired(cs, "B", "Z") for cs in groups],
    }


def joint_summary(proxy: dict, stage: str) -> dict:
    rows = join(proxy, stage)
    other = [
        {**w, "cities": {k: c for k, c in w["cities"].items() if k not in CITIES}}
        for w in rows[-52:-4]
    ]
    if any(len(w["cities"]) != 46 for w in other):
        raise ValueError("incorrect diagnostic panel")
    return {
        "all": summary(rows),
        "recent": summary(rows[-70:]),
        "non_donors": summary(other),
        "turn": attribution(
            [w for w in other if "2022-10" <= w["origin"][:7] <= "2023-02"]
        ),
    }


def gates(proxy: dict, joint: dict) -> dict:
    out = {}
    for name, p in (
        ("primary", proxy["primary"]),
        ("external", proxy["external"]),
        ("joint", joint),
    ):
        for stage in ("initial", "revision"):
            for period in ("all", "recent"):
                g = p[stage][period]
                b = g["scores"]["B"]
                out[f"{name}_{stage}_{period}"] = all(
                    b["hits"] >= g["scores"][k]["hits"] + int(stage == "initial")
                    and b["mae_pp"] <= g["scores"][k]["mae_pp"] + EPSILON_PP
                    and b["balanced"] >= g["scores"][k]["balanced"]
                    and all(g["by_truth"][s]["B-" + k]["net"] >= 0 for s in ("-1", "1"))
                    for k in ("D", "Z")
                )
                if stage == "initial":
                    out[f"{name}_{period}_controls"] = all(
                        g["pairs"]["B-" + k]["net"] >= 0 for k in "MNX"
                    )
    g = joint["initial"]["all"]
    for k in ("B-D", "B-Z"):
        out[k + "_years"] = all(v[k] > 0 for v in g["omit_year"].values())
        out[k + "_blocks"] = all(
            v[k]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
        )
    return out
