"""Test whether laggards weaken before prior leaders when both household flows slow."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_funds_downside import summarize
from .run_city_inventory_brake import frozen
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_rebound_fade import histories
from .run_city_regime import _verified
from .run_city_saving_release import balances, impulses

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SAVING_SPLIT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "3916adaf2bc264c361b41b38a405ae99396e8c1205e86aaf90d2b2b45804c0a6"
PARENT = OUTPUT_ROOT / "city-saving-leader-20261213-v1.json"
PARENT_SHA = "4bbee2707af3c687f53f091cbc7d84fbccdbeb980db34d3dabfd3c08b7903fce"


def pools(end: date, at: str) -> dict:
    months = [add_months(end, j) for j in range(-14, 1)]
    if months[0] < date(2013, 1, 1):
        return {}
    out = {}
    for cal in histories().values():
        if any(str(cal[d][0]) > at for d in months):
            return {}
        for city in cal[end][1]:
            ticks = [round(cal[d][1][city] * 10) for d in months]
            out[city] = (
                prod(ticks[:-3]),
                prod(ticks[-9:-3]),
                prod(ticks[-3:]) - 10**9,
                ticks[-1] - 1000,
                ticks[-1] < min(ticks[-3:-1]),
            )
    if len(out) != 52:
        raise ValueError("changed reference cities")
    return out


def split(pool: dict, k: str, j: int) -> tuple[bool, bool, bool]:
    others = [row for h, row in pool.items() if h != k]
    if len(others) != 51:
        raise ValueError("expected 51 peers")
    center = sorted(v[j] for v in others)[25]

    def majority(group: int, sign: int) -> bool:
        values = [row[2] for row in others if group * (row[j] - center) > 0]
        return 2 * sum(sign * x > 0 for x in values) > len(values)

    return (
        pool[k][j] < center,
        majority(-1, -1) and majority(1, 1),
        majority(-1, 1) and majority(1, -1),
    )


def decide(f: dict, old: dict, k: str, pool: dict, flow: dict) -> dict:
    x = f["B"]
    prior = old["N"] != x
    if (
        old["X"] != x
        or any(old[j] != f[j] for j in "UQTDZ")
        or (prior and (old["N"] != -x / 2 or x <= 0 or x != f["Z"] or x != f["D"]))
    ):
        raise ValueError("changed partition forecast")
    eligible = not prior and direction(x) > 0 and x == f["Z"] == f["D"]

    both = flow["saving"] == flow["loan"] == -1
    active = eligible and bool(pool) and pool[k][2] > 0
    low, forward, reverse = split(pool, k, 0) if active else (False, False, False)
    alt, shift, _ = split(pool, k, 1) if active else (False, False, False)
    slower = active and pool[k][4]
    main = forward and slower and low
    return forecast(
        f,
        (prior or (both and main), prior or (both and forward and slower), prior),
        flow=flow,
        weak=low,
        divergence=forward,
        latest=pool[k][3] if pool else None,
        variants=[
            main,
            main and flow["loan"] == -1,
            both and low and reverse and slower,
            both and low and forward,
            both and alt and shift and slower,
        ],
    )


def focus(ws: list[dict]) -> dict:
    cells = [c for w in ws for c in w["cities"].values()]
    changed = [
        (w["origin"], k, c)
        for w in ws
        for k, c in w["cities"].items()
        if c["forecast_pct"]["B"] != c["forecast_pct"]["N"]
    ]
    variants = {}
    for i, name in enumerate(("price", "loan", "reverse", "no_fade", "half")):
        changes = [-c["observed_sign"] for c in cells if c["variants"][i]]
        variants[name] = {
            "gained": changes.count(1),
            "lost": changes.count(-1),
            "net": sum(changes),
        }
    return {
        **summarize(ws),
        "variants": variants,
        "unrestricted": paired(cells, "M", "N"),
        "latest": {
            str(v): paired(
                [c for _, _, c in changed if direction(c["latest"]) == v], "B", "N"
            )
            for v in (-1, 0, 1)
        },
        "outside_two": paired(
            [
                c
                for w in ws
                if w["origin"][:4] not in ("2014", "2021")
                for c in w["cities"].values()
            ],
            "B",
            "N",
        ),
        "origins": [[t, k, c["observed_sign"]] for t, k, c in changed],
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    old = frozen(parent)

    source, saving, credit = balances()
    acquired = min(row["input_available_at"] for row in source["sources"])

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= min(
            parent["credit_first_available_day"],
            parent["inventory_available_at"][:10],
            acquired[:10],
        ):
            raise ValueError("review acquisition clock")
        flow = impulses(saving, credit, issued, m)
        end = date.fromisoformat(m + "-01")

        groups = pools(end, issued)
        return {
            k: decide(c["forecast_pct"], old[t, issued, m, k], k, groups, flow)
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_saving_split", rule, focus)
    events(doc)
    for field in ("inputs", "code_sha256"):
        doc[field].update(parent[field])
    doc["inputs"][PARENT.name] = PARENT_SHA
    for field in (
        "saving_first_available_at",
        "inventory_available_at",
        "credit_first_available_day",
    ):
        doc[field] = parent[field]
    for stage, g in doc["joint"].items():
        info = g["focus"]

        alt = info["variants"]
        net = info["events"]["net"]
        doc["checks"][stage + "_transfer"] = (
            alt["half"]["net"] > 0 and info["outside_two"]["net"] > 0
        )
        doc["checks"][stage + "_first_local"] = (
            info["events"]["first_by_city"]["net"] > 0
        )
        doc["checks"][stage + "_controls"] = (
            net >= alt["loan"]["net"] and net > alt["reverse"]["net"]
        )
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
