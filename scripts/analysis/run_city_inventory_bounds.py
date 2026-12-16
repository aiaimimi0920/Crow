"""Audit rounded outcome labels and overlapping six-month event clusters."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import fsum, prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_five_panels import load_inputs
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_INVENTORY_BOUNDS_PROTOCOL_20261213.md"
PROTOCOL_SHA = "42237800e587b44586dbaac7c7fd3926e5c4dd34cc78802e7b969a5cc1d2514e"
PARENT = OUTPUT_ROOT / "city-inventory-credit-20261213-v1.json"
PARENT_SHA = "75e392fcb58549465ce69b808a3f3a9c36fca021b3f5626495d22f3ced52243f"


def targets(values: list[float]) -> tuple[float, float, float]:
    ticks = [round(x * 10) for x in values]
    if len(ticks) != 6 or any(
        v <= 0 or v / 10 != x for v, x in zip(ticks, values, strict=True)
    ):
        raise ValueError("need six positive printed monthly indices")

    def endpoint(step: int) -> float:
        return 100 * (prod(2 * x + step for x in ticks) - 2000**6) / 2000**6

    return endpoint(-1), endpoint(0), endpoint(1)


def diff(y: float, b: float, x: float) -> tuple[int, float]:
    return int(b * y > 0) - int(x * y > 0), abs(b - y) - abs(x - y)


def entry(
    c: dict, city: str, origin: str, ys: tuple[float, float, float], key: str
) -> dict:
    b, x = (c["forecast_pct"][j] for j in ("B", key))
    if b * x >= 0:
        raise ValueError("not a direction reversal")
    hit, err = zip(*(diff(y, b, x) for y in ys), strict=True)
    t = date.fromisoformat(origin)
    return {
        "city": city,
        "origin": origin,
        "index": t.year * 12 + t.month,
        "forecast": b,
        "baseline": x,
        "targets": ys,
        "net": hit[1],
        "lower": min(hit),
        "upper": max(hit),
        "mae": err[1],
        "minimum": min(err),
        "maximum": max(err),
    }


def collect(ws: list[dict], cal: Calendar) -> list[dict]:
    rows = []
    for w in ws:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        months = [add_months(t, j) for j in range(1, 7)]
        if (
            str(months[-1])[:7] != w["target_month"]
            or str(max(cal[m][0] for m in months)) != w["label_ready"]
        ):
            raise ValueError("changed target clock")
        for k, c in w["cities"].items():
            ys = targets([cal[m][1][k] for m in months])
            if (
                abs(ys[1] - c["observed_pct"]) > 1e-10
                or (int(ys[1] > 0) - int(ys[1] < 0)) != c["observed_sign"]
            ):
                raise ValueError("changed published label")
            for key in "XNM":
                if c["forecast_pct"][key] != c["forecast_pct"]["B"]:
                    rows.append({"control": key, **entry(c, k, w["origin"], ys, key)})
    return rows


def totals(events: list[dict]) -> dict:
    return {
        "changed": len(events),
        "certain_wins": sum(e["lower"] == 1 for e in events),
        "certain_losses": sum(e["upper"] == -1 for e in events),
        "sensitive": sum(e["lower"] != e["upper"] for e in events),
        **{k: sum(e[k] for e in events) for k in ("lower", "net", "upper")},
    }


def audit(events: list[dict], n: int) -> dict:
    blocks: list[list[dict]] = []
    seen: dict[str, list[dict]] = {}
    starts = []
    conflict = False
    for e in sorted(events, key=lambda v: v["index"]):
        if not blocks or e["index"] - blocks[-1][-1]["index"] >= 6:
            blocks.append([])
        blocks[-1].append(e)
        past = seen.setdefault(e["city"], [])
        if not past or e["index"] - past[-1]["index"] >= 6:
            starts.append(e)
        if any(
            e["index"] - v["index"] < 6 and e["forecast"] * v["forecast"] < 0
            for v in past
        ):
            conflict = True
        past.append(e)
    groups = [
        {
            "first": g[0]["origin"],
            "last": g[-1]["origin"],
            "cities": len({e["city"] for e in g}),
            **totals(g),
        }
        for g in blocks
    ]
    summary = totals(events)
    strongest = sorted((g["lower"] for g in groups), reverse=True)[:2]
    return {
        **summary,
        "n": n,
        "opposed_overlap": conflict,
        "events": groups,
        "first_by_city": totals(starts),
        "after_two_lower": summary["lower"] - sum(max(0, z) for z in strongest),
        "mae_delta_pp": [
            fsum(e[k] for e in events) / n for k in ("minimum", "mae", "maximum")
        ],
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    _verified(PROTOCOL, PROTOCOL_SHA)
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    meta, _, prices, *_ = load_inputs()
    if (
        meta["retrieval"] != parent["retrieval"]
        or parent["verified_forecast_accuracy"] is not None
    ):
        raise ValueError("review prospective evidence")
    result: dict = {}
    for stage in ("initial", "revision"):
        changed = {
            name: collect(g[stage]["windows"], prices[name])
            for name, g in parent["publication_proxy"].items()
        }
        stats: dict = {}
        for name in ("primary", "external", "joint"):
            g = (
                parent["joint"][stage]
                if name == "joint"
                else parent["publication_proxy"][name][stage]
            )
            events = [
                e
                for group, rows in changed.items()
                if name in (group, "joint")
                for e in rows
            ]
            stats[name] = {}
            for period in ("all", "recent"):
                panel = g[period]
                if panel["n"] != (
                    52 if name == "joint" else 4 if name == "primary" else 12
                ) * (70 if period == "recent" else 175 if name == "primary" else 156):
                    raise ValueError("changed denominator")
                stats[name][period] = {}
                for key in "XNM":
                    part = [
                        e
                        for e in events
                        if panel["first"] <= e["origin"] <= panel["last"]
                        and e["control"] == key
                    ]
                    out = audit(part, panel["n"])
                    ref = panel["pairs"]["B-" + key]
                    if (
                        out["net"] != ref["net"]
                        or abs(out["mae_delta_pp"][1] - ref["mae_delta_pp"]) > 1e-10
                    ):
                        raise ValueError("changed paired result")
                    stats[name][period][key] = out
        result[stage] = {"summary": stats, "changed": changed}
    path = "scripts/analysis/run_city_inventory_bounds.py"
    return {
        "kind": "inventory_target_sensitivity_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": {
            **parent["code_sha256"],
            path: sha256((ROOT / path).read_bytes()).hexdigest(),
        },
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "verified_forecast_accuracy": None,
        "historical_vintage_verified": False,
        "retrieval": parent["retrieval"],
        "audit": result,
        "stable_after_two": all(
            stage["summary"][name]["all"]["X"]["after_two_lower"] > 0
            for stage in result.values()
            for name in ("primary", "external")
        ),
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
