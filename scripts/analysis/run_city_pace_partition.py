"""Exact and random fixed partitions for the post hoc disagreement rule."""

from __future__ import annotations

import argparse
import json
from datetime import date
from fractions import Fraction
from hashlib import sha256
from math import comb
from random import Random

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_cycle_stress import join
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_inventory_pace import focus as pace_focus
from .run_city_pace_diffusion import diffusion
from .run_city_rebound_fade import GROUPS, histories
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PACE_PARTITION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "ac9149c54a39f49953b67a26594bf46e8767eab57984c0c5d3e24e578dc45fd6"
PARENT = OUTPUT_ROOT / "city-pace-diffusion-20261213-v1.json"
PARENT_SHA = "17a361cdcf3713811f570d80fbd8e457ed596f10a862825fe1ec14caf6bfa528"
SIZES = (16, 16, 20)


def discord(a: int, b: int, k: int, i: int) -> bool:
    return (2 * i > a) != (2 * (k - i) > b)


def probability(a: int, b: int, k: int) -> Fraction:
    if min(a, b) <= 0 or not 0 <= k <= a + b:
        raise ValueError("invalid partition")
    count = sum(
        comb(k, i) * comb(a + b - k, a - i)
        for i in range(max(0, k - b), min(k, a) + 1)
        if discord(a, b, k, i)
    )
    return Fraction(count, comb(a + b, a))


def panels(prices: dict) -> list[set[str]]:
    groups = [
        {k for name in names for k in prices[name][min(prices[name])][1]}
        for names in GROUPS
    ]
    if tuple(map(len, groups)) != SIZES or len(set.union(*groups)) != sum(SIZES):
        raise ValueError("invalid reference panel")
    return groups


def voters(groups: list[set[str]], index: int) -> tuple[list[str], int, int]:
    x, y = [g for j, g in enumerate(groups) if j != index]
    return sorted(x | y), len(x), len(y)


def partitions(groups: list[set[str]]) -> list[list[int]]:
    rng = Random(20261213)
    draws: list[list[int]] = [[] for _ in groups]
    sizes = [voters(groups, j) for j in range(len(groups))]
    for _ in range(4000):
        for j, (names, a, b) in enumerate(sizes):
            draws[j].append(sum(1 << i for i in rng.sample(range(a + b), a)))
    return draws


def decide(
    k: str,
    f: dict,
    old: dict,
    branch: str | None,
    pool: dict,
    groups: list[set[str]],
    nonrise: set[str],
) -> dict:
    x = f["B"]
    prior = old["N"] != x
    early = bool(old["early"])
    if x != old["X"] or (
        early and (prior or not branch or x <= 0 or x != f["Z"] or x != f["D"])
    ):
        raise ValueError("changed additional warning")
    single = False
    chance = Fraction()
    split = None
    if early:
        j = next(j for j, g in enumerate(groups) if k in g)
        peers = [g for i, g in enumerate(groups) if i != j]
        names, a, b = voters(groups, j)
        mask = sum(1 << i for i, h in enumerate(names) if h in nonrise)
        count = mask.bit_count()
        i = len(nonrise & peers[0])
        single = discord(a, b, count, i)
        if (
            not pool
            or (old["M"] != old["B"]) != single
            or any(len(g & nonrise) != pool[next(iter(g))][1] for g in peers)
        ):
            raise ValueError("different diffusion votes")
        chance = probability(a, b, count)
        split = {
            "group": j,
            "mask": mask,
            "a": a,
            "b": b,
            "count": count,
            "first": i,
            "chance": [chance.numerator, chance.denominator],
        }
    out = forecast(
        f, (prior or 2 * chance > 1, prior or single, prior), branch=branch, split=split
    )
    if out["forecast_pct"]["N"] != old["N"]:
        raise ValueError("changed credit control")
    return out


def random_effects(ws: list[dict], draws: list[list[int]]) -> dict:
    rows = [(w, k, c) for w in ws for k, c in w["cities"].items() if c["split"]]
    n = len(draws[0])
    gained = [0] * n
    lost = [0] * n
    expected = [Fraction(), Fraction()]
    selected = []
    for w, k, c in rows:
        s = c["split"]
        y = c["observed_sign"]
        if c["forecast_pct"]["M"] != c["forecast_pct"]["N"]:
            selected.append(
                {
                    "city": k,
                    "origin": w["origin"],
                    "reference_month": w["reference_month"],
                    "net": -y,
                }
            )
        if not y:
            continue
        side = int(y > 0)
        expected[side] += Fraction(*s["chance"])
        counts = lost if side else gained
        for line, mask in enumerate(draws[s["group"]]):
            if discord(s["a"], s["b"], s["count"], (s["mask"] & mask).bit_count()):
                counts[line] += 1
    net = [a - b for a, b in zip(gained, lost, strict=True)]
    actual = sum(r["net"] for r in selected)
    dates = sorted({date.fromisoformat(r["origin"]) for r in selected})
    parts: list[list[date]] = []
    for d in dates:
        if (
            not parts
            or (d.year - parts[-1][-1].year) * 12 + d.month - parts[-1][-1].month >= 6
        ):
            parts.append([])
        parts[-1].append(d)
    increments = [
        sum(r["net"] for r in selected if date.fromisoformat(r["origin"]) in block)
        for block in parts
    ]
    return {
        "selected": selected,
        "increments": increments,
        "after_two": actual
        - sum(sorted([v for v in increments if v > 0], reverse=True)[:2]),
        "draws": n,
        "at_least_observed": sum(v >= actual for v in net),
        "perfect_at_least_observed": sum(
            v >= actual and not z for v, z in zip(net, lost, strict=True)
        ),
        "distribution": {
            k: {
                "mean": sum(values) / n,
                "exact": float(e),
                "min": min(values),
                "max": max(values),
            }
            for k, values, e in (
                ("gained", gained, expected[0]),
                ("lost", lost, expected[1]),
                ("net", net, expected[0] - expected[1]),
            )
        },
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    calls = {
        (w["origin"], w["issued_on"], w["reference_month"], k): (
            {**c["forecast_pct"], "early": c["early"]},
            c["branch"],
        )
        for p in parent["publication_proxy"].values()
        for group in p.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }
    prices = histories()
    groups = panels(prices)
    draws = partitions(groups)

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= min(
            parent["credit_first_available_day"], parent["inventory_available_at"][:10]
        ):
            raise ValueError("review acquisition clock")
        end = date.fromisoformat(m + "-01")
        pool = diffusion(prices, end, issued)
        nonrise = (
            {
                k
                for group in prices.values()
                for k, v in group[end][1].items()
                if v <= 100
            }
            if pool
            else set()
        )
        return {
            k: decide(
                k, c["forecast_pct"], *calls[t, issued, m, k], pool, groups, nonrise
            )
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_pace_partition", rule, pace_focus)
    events(doc)
    for stage, g in doc["joint"].items():
        ws = join(doc["publication_proxy"], stage)
        calendar = doc["publication_proxy"]["external"][stage]["windows"]
        for w, source in zip(ws, calendar, strict=True):
            if w["origin"] != source["origin"]:
                raise ValueError("misaligned input month")
            w["reference_month"] = source["reference_month"]
        results = random_effects(ws, draws)
        if (
            sum(results["increments"])
            != paired([c for w in ws for c in w["cities"].values()], "M", "N")["net"]
        ):
            raise ValueError("changed observed split")
        g["focus"]["partition"] = results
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
