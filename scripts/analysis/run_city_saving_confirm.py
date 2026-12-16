"""Compare two disjoint price panels before changing a directional forecast."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .run_city_funds_downside import summarize
from .run_city_inventory_brake import frozen
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_regime import _verified
from .run_city_saving_leader import leader, paths
from .run_city_saving_leader import pools as quarters
from .run_city_saving_release import balances, impulses
from .run_city_saving_split import PARENT as UP
from .run_city_saving_split import PARENT_SHA as UP_SHA
from .run_city_saving_split import pools as years
from .run_city_saving_split import split

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SAVING_CONFIRM_PROTOCOL_20261213.md"
PROTOCOL_SHA = "645e176254a808da08cd3e8d7dcc8a0c46d712dd98d2599b1059e93f35b4a793"
PARENT = OUTPUT_ROOT / "city-saving-split-20261213-v1.json"
PARENT_SHA = "7f942622e50e397ccbc21f601a114e53e271845dd0b26e96fcde09ae2622d82f"


def divergence(ref: dict) -> bool:
    values = sorted(v[0] for v in ref.values())
    if not values:
        return False
    center = values[len(values) // 2] + values[(len(values) - 1) // 2]
    for side in (-1, 1):
        returns = [q for y, q in ref.values() if side * (2 * y - center) > 0]
        if 2 * sum(side * r > 0 for r in returns) <= len(returns):
            return False
    return True


def references(cal: Calendar, end: date, at: str) -> tuple[dict, dict]:
    months = [add_months(end, j) for j in range(-14, 1)]

    def available(seq: list[date]) -> bool:
        return seq[0] >= min(cal) and all(str(cal[m][0]) <= at for m in seq)

    q = {}
    y = {}
    if available(months[-3:]):
        for k in BASKET:
            q[k] = paths([round(cal[m][1][k] * 10) for m in months[-3:]])
    if available(months):
        for k in BASKET:
            y[k] = (
                prod(round(cal[m][1][k] * 10) for m in months[:-3]),
                q[k][0] - 10**9,
            )
    return q, y


def decide(
    f: dict,
    old: dict,
    up: dict,
    k: str,
    q: dict,
    y: dict,
    other: tuple[dict, dict],
    flow: dict,
) -> dict:
    x = f["B"]
    n = old["N"]
    prior = n != x
    if n != up["N"] or any(
        h["X"] != x or any(h[j] != f[j] for j in "UQTDZ") for h in (old, up)
    ):
        raise ValueError("unmatched prior forecast")
    eligible = not prior and x == f["Z"] == f["D"]
    weak = flow["saving"] == flow["loan"] == -1
    a = b = False
    without = []
    if eligible and direction(x) < 0 and q:
        own = q[k]
        a = leader(k, own, q)[0]
        external = other[0]

        def call(ref: dict) -> bool:
            return leader(k, own, ref)[0]
    elif eligible and direction(x) > 0 and y and y[k][2] > 0 and y[k][4]:
        a = split(y, k, 0)[1]
        external = other[1]
        call = divergence
    else:
        external = {}
        call = divergence
    if external:
        b = call(external)
        if a and weak:
            without = [
                name
                for name in BASKET
                if call({h: v for h, v in external.items() if h != name})
            ]
    left = weak and a
    right = weak and b
    if (up["B"], old["M"]) != (
        -x / 2 if left and x < 0 else n,
        -x / 2 if left and x > 0 else n,
    ):
        raise ValueError("changed union of prior rules")
    return forecast(
        f,
        (prior or (left and right), prior or right, prior),
        left=left,
        right=right,
        raw=a and b,
        without=without,
    )


def focus(ws: list[dict]) -> dict:
    cells = [c for w in ws for c in w["cities"].values()]

    def effects(rows: list[dict]) -> dict:
        changes = [-c["forecast_sign"]["N"] * c["observed_sign"] for c in rows]
        return {
            "n": len(rows),
            "gained": changes.count(1),
            "lost": changes.count(-1),
            "net": sum(changes),
        }

    both = [c for c in cells if c["left"] and c["right"]]
    return {
        **summarize(ws),
        "overlap": {
            "left_only": effects([c for c in cells if c["left"] and not c["right"]]),
            "right_only": effects([c for c in cells if c["right"] and not c["left"]]),
            "both": effects(both),
            "union": effects([c for c in cells if c["left"] or c["right"]]),
            "raw": effects([c for c in cells if c["raw"]]),
            "up": effects([c for c in both if c["forecast_sign"]["B"] > 0]),
            "down": effects([c for c in both if c["forecast_sign"]["B"] < 0]),
        },
        "omitted": {
            k: effects([c for c in cells if k in c["without"]]) for k in BASKET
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
    up = frozen(json.loads(_verified(UP, UP_SHA)))
    ref = load_inputs()[1]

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

        qs = quarters(end, issued)
        annual = years(end, issued)
        external = references(ref, end, issued)
        return {
            k: decide(
                c["forecast_pct"],
                old[t, issued, m, k],
                up[t, issued, m, k],
                k,
                qs[0] if qs else {},
                annual,
                external,
                flow,
            )
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_saving_confirm", rule, focus)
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

        if info["overlap"]["both"]["net"] != info["events"]["net"]:
            raise ValueError("changed overlap")
        for field in ("outside_two", "non_beijing"):
            doc["checks"][stage + "_" + field] = info[field]["net"] > 0
        doc["checks"][stage + "_transfer"] = all(
            v["net"] > 0 for v in info["omitted"].values()
        )
        doc["checks"][stage + "_first_local"] = (
            info["events"]["first_by_city"]["net"] > 0
        )
        doc["checks"][stage + "_both"] = all(
            info["overlap"][k]["net"] > 0 for k in ("up", "down")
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
