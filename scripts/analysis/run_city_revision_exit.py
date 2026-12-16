"""Paired first revision versus the original call when an old month rolls out."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_direction_metrics import error, hit, scores
from .city_early_cross_source import CSV, PEERS, decode
from .city_five_panels import load_inputs
from .city_region_metrics import contrasts
from .city_reversal_metrics import paired
from .run_city_early_cross import extend
from .run_city_regime import _verified
from .run_city_repeat_warning import path

PARENT = OUTPUT_ROOT / "city-early-cross-20261213-v1.json"
PARENT_SHA = "54306decc693735f316aee53c9322d9cf7a236801549a5244dcb6cf005203df9"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REVISION_EXIT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "e2c63df55240245c4ab5b0389d9c9f4381e8dc7113bb32a74ff942d48a172cdd"
MODELS = "INBMAWH"


def predict(i: float, n: float, ticks: list[int], peers: list[int]) -> dict:
    if len(ticks) != 4 or len(peers) != 13:
        raise ValueError("incomplete revision inputs")
    d = direction(n)
    flip = direction(i) * d < 0
    unsupported = flip and (ticks[-1] - 1000) * d <= 0
    support = sum((x - 1000) * d > 0 for x in peers)
    roll = (
        unsupported
        and d * (prod(ticks[:3]) - 10**9) < 0
        and d * (prod(ticks[1:3]) - 10**6) > 0
        and d * (prod(ticks[1:]) - 10**9) > 0
    )
    pct = {
        "I": i,
        "N": n,
        "B": i if roll and support < 7 else n,
        "M": i if roll else n,
        "A": i if flip else n,
        "W": i if unsupported else n,
        "H": -n if roll else n,
    }
    return {
        "ticks": ticks,
        "support": support,
        "flip": flip,
        "roll": roll,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
    }


def window(cal: Calendar, ref: Calendar, early: dict, late: dict) -> dict:
    day = date.fromisoformat(early["origin"])
    t = day.replace(day=1)
    m = add_months(t, -1)
    end = add_months(t, 6)
    at = cal[m][0]
    if (
        day.day != 12
        or not day < at < add_months(t, 1)
        or at != ref[m][0]
        or early["origin"] != late["origin"]
        or early["issued_on"] != early["origin"]
        or late["issued_on"] != str(at)
        or early["cities"].keys() != late["cities"].keys()
        or early["reference_month"] != str(add_months(m, -1))[:7]
        or late["reference_month"] != str(m)[:7]
        or any(
            w["label_ready"] != str(cal[end][0])
            or w.get("target_month", str(end)[:7]) != str(end)[:7]
            for w in (early, late)
        )
    ):
        raise ValueError("unpaired revision clock")
    peers = [round(ref[m][1][k] * 10) for k in PEERS]
    calls = {}
    for k, c in late["cities"].items():
        ticks = path(cal, k, add_months(m, -1), day, 3) + path(cal, k, m, at, 1)
        calls[k] = predict(
            early["cities"][k]["forecast_pct"]["N"],
            c["forecast_pct"]["N"],
            ticks,
            peers,
        )
    for k, c in calls.items():
        labels = path(cal, k, end, cal[end][0], 6)
        if not labels or cal[add_months(t, 1)][0] <= at:
            raise ValueError("missing or premature label")
        y = (prod(labels) - 10**18) / 10**16
        if any(abs(w["cities"][k]["observed_pct"] - y) > 1e-10 for w in (early, late)):
            raise ValueError("changed outcome")
        c.update(observed_pct=y, observed_sign=direction(y))
    return {
        "origin": str(day),
        "issued_on": str(at),
        "reference_month": str(m)[:7],
        "label_ready": str(cal[end][0]),
        "cities": calls,
    }


def summarize(ws: list[dict]) -> dict:
    months = [list(w["cities"].values()) for w in ws]
    cs = [c for row in months for c in row]
    years = sorted({w["origin"][:4] for w in ws})
    annual = {
        y: paired(
            [c for w in ws if w["origin"].startswith(y) for c in w["cities"].values()],
            "B",
            "N",
        )["net"]
        for y in years
    }
    out = {
        "n": len(cs),
        "scores": {k: scores(cs, k) for k in MODELS},
        "pairs": {k: paired(cs, k, "N") for k in MODELS if k != "N"},
        "flip_count": sum(c["flip"] for c in cs),
        "exit_count": sum(c["roll"] for c in cs),
        "by_side": {
            str(v): paired([c for c in cs if c["observed_sign"] == v], "B", "N")
            for v in (-1, 1)
        },
        "annual": annual,
        "drop_two": sum(annual.values()) - sum(sorted(annual.values())[-2:]),
    }
    if len(ws) >= 24:
        deltas = {
            k: np.array(
                [
                    [
                        sum(hit(c, k) - hit(c, "N") for c in row),
                        sum(error(c, k) - error(c, "N") for c in row),
                    ]
                    for row in months
                ]
            )
            for k in "BMAW"
        }
        out["intervals"] = contrasts(deltas, [w["origin"] for w in ws], len(cs))
    return out


def report(ws: list[dict]) -> dict:
    return {
        "all": summarize(ws),
        "recent": summarize(ws[-70:]),
        "weak_years": summarize([w for w in ws if "2022" <= w["origin"][:4] <= "2025"]),
    }


def acceptable(g: dict, strict: bool) -> bool:
    x = g["pairs"]["B"]
    return (
        x["net"] >= int(strict)
        and x["mae_delta_pp"] <= 0
        and g["scores"]["B"]["directional_n"] >= g["scores"]["N"]["directional_n"]
        and all(b["net"] >= 0 for b in g["by_side"].values())
    )


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    meta, ref, panels, _, _ = load_inputs()
    history = extend(decode(_verified(CSV, parent["early_csv_sha256"])), ref, panels)
    meta["inputs"].update(parent["inputs"])
    meta["inputs"][PARENT.name] = PARENT_SHA
    meta["code_sha256"].update(parent["code_sha256"])
    file = "scripts/analysis/run_city_revision_exit.py"
    meta["code_sha256"][file] = sha256((ROOT / file).read_bytes()).hexdigest()
    proxy = {}
    for name, p in {**parent["publication_proxy"], "extra": parent["extra"]}.items():
        cal = history if name == "extra" else panels[name]
        ws = [
            window(cal, history, a, b)
            for a, b in zip(
                p["initial"]["windows"], p["revision"]["windows"], strict=True
            )
        ]
        if name == "extra":
            extra: dict = {
                "windows": ws,
                "main": summarize(ws[:9]),
                "bridge": summarize(ws[9:]),
                "full": summarize(ws),
            }
        else:
            proxy[name] = {"windows": ws, **report(ws)}
    common = []
    for group in zip(*(p["windows"][-156:] for p in proxy.values()), strict=True):
        cities = {k: c for w in group for k, c in w["cities"].items()}
        if len(cities) != 52 or any(
            len({w[k] for w in group}) != 1
            for k in ("origin", "issued_on", "label_ready")
        ):
            raise ValueError("unpaired cities")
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
    return {
        **meta,
        "kind": "city_revision_exit_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "early_csv_sha256": parent["early_csv_sha256"],
        "publication_proxy": proxy,
        "joint": joint,
        "extra": extra,
        "checks": checks,
        "passed": all(checks.values()),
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
