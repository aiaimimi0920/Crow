"""Cross-city control for a repeated local seasonal premium in the target half-year."""

from __future__ import annotations

import argparse
import json
from datetime import date
from functools import cache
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

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_LOCAL_CALENDAR_PROTOCOL_20261213.md"
PROTOCOL_SHA = "9164be031b99781a506a8c1a02c7be8755d9394a350c66f18cc342816387298f"
PARENT = OUTPUT_ROOT / "city-pace-partition-20261213-v1.json"
PARENT_SHA = "31ed063d9b92adde0c317d90e32c7ae7e111c7e857ee3a6c0ec35568a0037385"


SCALE = 4 * 10**16


def contrast(ticks: list[int]) -> int:
    if len(ticks) != 18:
        raise ValueError("need three consecutive half-years")
    return 2 * prod(ticks[6:12]) - prod(ticks[:6]) - prod(ticks[12:])


def exclude(values: dict[str, int]) -> dict[str, tuple[int, int]]:
    if len(values) != 52:
        raise ValueError("need 52 distinct cities")
    ranks = sorted(values.values())
    return {
        k: (v, v - (ranks[26] if v <= ranks[25] else ranks[25]))
        for k, v in values.items()
    }


@cache
def premium(anchor: date) -> tuple[date, dict[str, tuple[int, int]]]:
    months = [add_months(anchor, i) for i in range(-5, 13)]
    data = histories()
    day = max(cal[m][0] for cal in data.values() for m in months)
    raw = {
        k: contrast([round(cal[m][1][k] * 10) for m in months])
        for cal in data.values()
        for k in cal[anchor][1]
    }
    return day, exclude(raw)


def calendar(t: date, at: date) -> dict[str, list[tuple[int, int]]]:
    if add_months(t, -77) < date(2013, 1, 1):
        return {}
    records = [premium(add_months(t, -12 * i)) for i in range(2, 7)]
    if any(day > at for day, _ in records):
        raise ValueError("unpublished seasonal history")
    return {k: [row[k] for _, row in records] for k in records[0][1]}


def counts(pairs: list[tuple[int, int]], drop: float) -> tuple[int, int]:
    if len(pairs) not in (0, 5):
        raise ValueError("incomplete matched seasons")
    return sum(min(a, r) / SCALE > drop for a, r in pairs), sum(
        a / SCALE > drop for a, _ in pairs
    )


def decide(
    f: dict, old: dict, current: list[tuple[int, int]], earlier: list[tuple[int, int]]
) -> dict:
    x = f["B"]
    prior = old["B"] != x
    if (
        old["X"] != x
        or any(old[j] != f[j] for j in "UQTDZ")
        or (prior and (old["B"] != -x / 2 or x <= 0 or x != f["Z"] or x != f["D"]))
    ):
        raise ValueError("changed partition forecast")
    eligible = not prior and direction(x) < 0 and x == f["Z"] == f["D"]

    b, m = counts(current, -x)
    fake, _ = counts(earlier, -x)
    return forecast(
        f,
        (prior or (eligible and b >= 4), prior or (eligible and m >= 4), prior),
        eligible=eligible,
        years=len(current),
        wins=b,
        local_wins=m,
        shifted=eligible and fake >= 4 if earlier else None,
    )


def focus(ws: list[dict]) -> dict:
    def subset(group: list[dict]) -> dict:
        return {key: paired(group, key, "N") for key in "BM"}

    cells = [c for w in ws for c in w["cities"].values()]
    ready = [c for c in cells if c["years"]]
    matched = [c for c in ready if c["shifted"] is not None]
    return {
        **summarize(ws),
        "ready": subset(ready),
        "eligible": sum(c["eligible"] for c in ready),
        "matched": subset(matched),
        "shifted": {
            str(v): sum(c["shifted"] and c["observed_sign"] == v for c in matched)
            for v in (-1, 0, 1)
        },
        "beijing_recent": subset([w["cities"]["北京"] for w in ws[-70:]]),
        "non_beijing": subset(
            [c for w in ws for k, c in w["cities"].items() if k != "北京"]
        ),
        "by_count": {
            str(i): subset([c for c in ready if c["eligible"] and c["wins"] == i])
            for i in range(6)
        },
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    old = frozen(parent)

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= min(
            parent["credit_first_available_day"], parent["inventory_available_at"][:10]
        ):
            raise ValueError("review acquisition clock")
        start = date.fromisoformat(t).replace(day=1)
        at = date.fromisoformat(issued)
        actual = calendar(start, at)
        earlier = calendar(add_months(start, -6), at)
        return {
            k: decide(
                c["forecast_pct"],
                old[t, issued, m, k],
                actual[k] if actual else [],
                earlier[k] if earlier else [],
            )
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_local_calendar", rule, focus)
    events(doc)
    doc["code_sha256"].update(parent["code_sha256"])
    doc["inputs"][PARENT.name] = PARENT_SHA
    for key in ("inventory_available_at", "credit_first_available_day"):
        doc[key] = parent[key]
    for stage, g in doc["joint"].items():
        info = g["focus"]
        doc["checks"][stage + "_outside_beijing"] = info["non_beijing"]["B"]["net"] > 0
        doc["checks"][stage + "_first_local"] = (
            info["events"]["first_by_city"]["net"] > 0
        )
        doc["checks"][stage + "_calendar"] = (
            info["matched"]["B"]["net"] > info["shifted"]["1"] - info["shifted"]["-1"]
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
