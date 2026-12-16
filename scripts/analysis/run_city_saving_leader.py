"""Separate persistent local leadership from a one-month spike in a weak market."""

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
from .run_city_rebound_fade import GROUPS, histories
from .run_city_regime import _verified
from .run_city_saving_release import balances, impulses

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SAVING_LEADER_PROTOCOL_20261213.md"
PROTOCOL_SHA = "3ed220c4567cda7312945e35625e7b55b42a5f0de8415c9f559d3ec12bb3d09b"
PARENT = OUTPUT_ROOT / "city-saving-release-20261213-v1.json"
PARENT_SHA = "73498d44c03dd396531f9e32ea94ec6683cfa10be3bd62897f807f95900c5e78"


def paths(ticks: list[int]) -> tuple[int, ...]:
    if len(ticks) != 3:
        raise ValueError("need a quarter")
    return (prod(ticks), *(prod(ticks[:i] + ticks[i + 1 :]) for i in range(3)))


def pools(end: date, at: str) -> list[dict]:
    months = [add_months(end, j) for j in range(-2, 1)]
    if months[0] < date(2013, 1, 1):
        return []
    groups = []
    for group in GROUPS:
        values = {}
        for name in group:
            cal = histories()[name]
            if any(str(cal[d][0]) > at for d in months):
                return []
            for city in cal[end][1]:
                values[city] = paths([round(cal[d][1][city] * 10) for d in months])
        groups.append(values)
    all_cities = {k: v for g in groups for k, v in g.items()}
    if len(all_cities) != 52:
        raise ValueError("changed reference cities")
    return [all_cities, *groups]


def leader(k: str, own: tuple[int, ...], pool: dict) -> tuple[bool, bool]:
    others = [row for name, row in pool.items() if name != k]
    if 2 * sum(row[0] < 1000**3 for row in others) <= len(others):
        return False, False

    def top(i: int) -> bool:
        return own[i] > 1000 ** (2 if i else 3) and 4 * sum(
            row[i] < own[i] for row in others
        ) >= 3 * len(others)

    return all(top(i) for i in range(1, 4)), top(0)


def decide(f: dict, old: dict, k: str, groups: list[dict], flow: dict) -> dict:
    x = f["B"]
    prior = old["N"] != x
    if (
        old["X"] != x
        or any(old[j] != f[j] for j in "UQTDZ")
        or (prior and (old["N"] != -x / 2 or x <= 0 or x != f["Z"] or x != f["D"]))
    ):
        raise ValueError("changed partition forecast")
    eligible = not prior and direction(x) < 0 and x == f["Z"] == f["D"]

    weak = flow["saving"] == flow["loan"] == -1
    flags = (
        [leader(k, groups[0][k], pool) for pool in groups]
        if eligible and groups
        else [(False, False)] * 4
    )
    local, whole = flags[0]
    return forecast(
        f,
        (prior or (weak and local), prior or local, prior),
        flow=flow,
        local=local,
        variants=[weak and a for a, _ in flags] + [weak and whole],
    )


def focus(ws: list[dict]) -> dict:
    cells = [c for w in ws for c in w["cities"].values()]
    local = [c for c in cells if c["local"]]
    groups: dict[str, list[dict]] = {}
    for c in local:
        f = c["flow"]
        groups.setdefault(str(f["saving"]) + "/" + str(f["loan"]), []).append(c)
    variants = {}
    for i, name in enumerate(("all", "main", "other", "wide", "whole")):
        changes = [c["observed_sign"] for c in cells if c["variants"][i]]
        variants[name] = {
            "gained": changes.count(1),
            "lost": changes.count(-1),
            "net": sum(changes),
        }
    return {
        **summarize(ws),
        "variants": variants,
        "local": paired(cells, "M", "N"),
        "flows": {k: paired(v, "M", "N") for k, v in groups.items()},
        "before_tail": paired(
            [c for w in ws[:-5] for c in w["cities"].values()], "B", "N"
        ),
        "non_beijing": paired(
            [c for w in ws for k, c in w["cities"].items() if k != "北京"], "B", "N"
        ),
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

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_saving_leader", rule, focus)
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
        if info["variants"]["all"]["net"] != info["events"]["net"]:
            raise ValueError("inconsistent leader results")
        for field in ("non_beijing", "before_tail"):
            doc["checks"][stage + "_" + field] = info[field]["net"] > 0
        doc["checks"][stage + "_transfer"] = all(
            info["variants"][k]["net"] > 0 for k in ("main", "other", "wide")
        )
        doc["checks"][stage + "_first_local"] = (
            info["events"]["first_by_city"]["net"] > 0
        )
        doc["checks"][stage + "_over_local"] = (
            info["events"]["net"] >= info["local"]["net"]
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
