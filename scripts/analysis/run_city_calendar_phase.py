"""Falsify the fixed calendar alignment while retaining the real decision clock."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from random import Random

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_calendar_trend import growth
from .run_city_funds_downside import summarize
from .run_city_inventory_brake import frozen
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_calendar import calendar, counts
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CALENDAR_PHASE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "b6ecc4a0cf3b3f2ac7e281048d615ebb7460033213164d77b2f593c13e84c60b"
PARENT = OUTPUT_ROOT / "city-calendar-trend-20261213-v1.json"
PARENT_SHA = "0cf238a5239ead34ad727a5c339b98410f2f1583740a4eb7e191f2963524a1c6"


OFFSETS = range(-6, 6)
CENTER = 6


def smooth(calls: list[bool]) -> list[bool]:
    if len(calls) != 12:
        raise ValueError("need twelve phases")
    return [v and calls[i - 1] and calls[(i + 1) % 12] for i, v in enumerate(calls)]


def decide(
    f: dict, old: dict, panels: list[list[tuple[int, int]]], ticks: list[int]
) -> dict:
    x = f["B"]
    prior = old["N"] != x
    if (
        old["X"] != x
        or any(old[j] != f[j] for j in "UQTDZ")
        or (prior and (old["N"] != -x / 2 or x <= 0 or x != f["Z"] or x != f["D"]))
    ):
        raise ValueError("changed partition forecast")
    eligible = not prior and direction(x) < 0 and x == f["Z"] == f["D"] and bool(panels)
    if len(ticks) != (12 if panels else 0):
        raise ValueError("incomplete trend window")
    annual = growth(ticks) if panels else None
    half = growth(ticks[-6:]) if panels else None

    eligible = eligible and annual is not None and annual > 0
    flags = (
        [
            eligible and half is not None and counts(values, max(-x, -half))[0] >= 4
            for values in panels
        ]
        if panels
        else [False] * 12
    )
    stable = smooth(flags)
    if panels and old["B"] != (-x / 2 if flags[CENTER] else old["N"]):
        raise ValueError("changed unshifted forecast")
    return forecast(
        f,
        (prior or stable[CENTER], prior or flags[CENTER], prior),
        ready=bool(panels),
        offsets=[i for i, v in zip(OFFSETS, flags, strict=True) if v],
    )


def focus(ws: list[dict]) -> dict:
    names = sorted(ws[0]["cities"])
    net = {key: {k: [0] * 12 for k in names} for key in "BM"}
    ready = 0
    for w in ws:
        for k, c in w["cities"].items():
            ready += int(c["ready"])
            calls = [i in c["offsets"] for i in OFFSETS]
            for key, flags in (("B", smooth(calls)), ("M", calls)):
                for j, active in enumerate(flags):
                    if active:
                        net[key][k][j] += c["observed_sign"]
    return {
        **summarize(ws),
        "ready": ready,
        "phase_by_city": net,
        "non_beijing": paired(
            [c for w in ws for k, c in w["cities"].items() if k != "北京"], "B", "N"
        ),
    }


def placebo(joint: dict, key: str) -> dict:
    names = sorted(joint["initial"]["focus"]["phase_by_city"][key])
    tables = {
        s: [g["focus"]["phase_by_city"][key][k] for k in names]
        for s, g in joint.items()
    }
    fixed = {
        s: [sum(v) for v in zip(*table, strict=True)] for s, table in tables.items()
    }
    rng = Random(20261213)
    draws: dict[str, list[int]] = {s: [] for s in tables}
    for _ in range(4000):
        pos = [rng.randrange(12) for _ in names]
        for s, table in tables.items():
            draws[s].append(sum(row[i] for row, i in zip(table, pos, strict=True)))
    return {
        "fixed": fixed,
        "expected": {s: sum(row) / 12 for s, row in fixed.items()},
        "means": {s: sum(row) / 4000 for s, row in draws.items()},
        "joint_ge": sum(
            all(draws[s][i] >= fixed[s][CENTER] for s in tables) for i in range(4000)
        ),
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    old = frozen(parent)

    def rule(cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= min(
            parent["credit_first_available_day"], parent["inventory_available_at"][:10]
        ):
            raise ValueError("review acquisition clock")
        start = date.fromisoformat(t).replace(day=1)
        at = date.fromisoformat(issued)

        groups = (
            [calendar(add_months(start, i), at) for i in OFFSETS]
            if add_months(start, -83) >= date(2013, 1, 1)
            else []
        )
        months = (
            [add_months(date.fromisoformat(m + "-01"), i) for i in range(-11, 1)]
            if groups
            else []
        )
        if any(cal[i][0] > at for i in months):
            raise ValueError("unpublished trend month")
        return {
            k: decide(
                c["forecast_pct"],
                old[t, issued, m, k],
                [p[k] for p in groups],
                [round(cal[i][1][k] * 10) for i in months],
            )
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_calendar_phase", rule, focus)
    events(doc)
    doc["code_sha256"].update(parent["code_sha256"])
    doc["inputs"][PARENT.name] = PARENT_SHA
    for key in ("inventory_available_at", "credit_first_available_day"):
        doc[key] = parent[key]

    doc["placebo"] = {k: placebo(doc["joint"], k) for k in "BM"}
    for stage, g in doc["joint"].items():
        info = g["focus"]
        doc["checks"][stage + "_outside_beijing"] = info["non_beijing"]["net"] > 0
        doc["checks"][stage + "_first_local"] = (
            info["events"]["first_by_city"]["net"] > 0
        )
        for key in "BM":
            fixed = doc["placebo"][key]["fixed"][stage]
            if (
                fixed[CENTER]
                != g["all"]["scores"][key]["hits"] - g["all"]["scores"]["N"]["hits"]
            ):
                raise ValueError("inconsistent centered phase")
        real = doc["placebo"]["B"]["fixed"][stage]
        doc["checks"][stage + "_best"] = real[CENTER] > max(
            real[:CENTER] + real[CENTER + 1 :]
        )
        single = doc["placebo"]["M"]["fixed"][stage]
        doc["checks"][stage + "_single"] = real[CENTER] >= single[CENTER]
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
