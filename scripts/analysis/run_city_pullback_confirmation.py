"""Short trend confirmation on the locked isolated pullback opportunity set."""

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
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .run_city_cycle_stress import join
from .run_city_isolated_pullback import summarize
from .run_city_regime import _verified

PROTOCOL = (
    ROOT / "docs/analysis/six-month/CITY_PULLBACK_CONFIRMATION_PROTOCOL_20261213.md"
)
PROTOCOL_SHA = "1b2f793404d35bf3f01f1df7b30955f40d37f1fabcdcb7a5674a02b22a25a28e"
PARENT = OUTPUT_ROOT / "city-isolated-pullback-20261213-v1.json"
PARENT_SHA = "76f58b6b0107ccf6894aeefac42362a91ae8df97b7ea35299e164dd20fef2590"


def breadth(ref: Calendar, m: date, at: date) -> int:
    history = [add_months(m, i) for i in (-2, -1, 0)]
    if any(ref[h][0] > at for h in history):
        raise ValueError("unpublished reference prices")
    return sum(prod(round(ref[h][1][k] * 10) for h in history) > 10**9 for k in BASKET)


def decide(f: dict, prior: dict, up: bool, count: int) -> dict:
    if prior["forecast_pct"]["X"] != f["B"]:
        raise ValueError("changed reference forecast")
    down = prior["forecast_sign"]["N"] < 0 < prior["forecast_sign"]["X"]
    candidate = prior["forecast_sign"]["B"] > 0 > prior["forecast_sign"]["N"]
    category = 2 * int(up) + int(count > 8)
    supported = category == 3
    return forecast(
        f,
        (down or (candidate and supported), down or (candidate and up), down),
        market=prior["market"],
        minority=prior["minority"],
        aligned=prior["aligned"] and (prior["market"] < 0 or supported),
        bucket=category if candidate else None,
        quarter_up=count,
    )


def focus(ws: list[dict]) -> dict:
    out = summarize(ws)
    cells = [c for w in ws for c in w["cities"].values()]
    states = {}
    for i in range(4):
        picked = [c for c in cells if c["bucket"] == i]
        states[str(i)] = {
            "n": len(picked),
            "rises": sum(c["observed_sign"] > 0 for c in picked),
            "falls": sum(c["observed_sign"] < 0 for c in picked),
        }
    return {**out, "states": states}


def effects(rows: list[dict]) -> list[tuple[int, int, float]]:
    result = []
    for mask in range(16):
        gain = loss = 0
        delta = 0.0
        for c in rows:
            x = c["forecast_pct"]["X"]
            pct = c["forecast_pct"]["N"]
            if c["bucket"] is not None and mask & (1 << c["bucket"]):
                pct = -x / 2
                gain += int(c["observed_sign"] > 0)
                loss += int(c["observed_sign"] < 0)
            delta += abs(pct - c["observed_pct"]) - abs(x - c["observed_pct"])
        result.append((gain, loss, delta / len(rows)))
    return result


def ceiling(proxy: dict) -> dict:
    feasible = set(range(16))
    net = {}
    for stage in ("initial", "revision"):
        common = join(proxy, stage)
        for group, ws in (
            ("primary", proxy["primary"][stage]["windows"]),
            ("external", proxy["external"][stage]["windows"]),
            ("joint", common),
        ):
            for period, block in (("all", ws), ("recent", ws[-70:])):
                cells = [c for w in block for c in w["cities"].values()]
                protected = {
                    s: paired([c for c in cells if c["observed_sign"] == s], "N", "X")[
                        "net"
                    ]
                    for s in (-1, 1)
                }
                for mask, (gain, loss, mae) in enumerate(effects(cells)):
                    if stage == "initial" and group == "joint" and period == "all":
                        net[mask] = gain - loss
                    if (
                        gain < loss
                        or protected[1] + gain < 0
                        or protected[-1] - loss < 0
                        or mae > EPSILON_PP
                    ):
                        feasible.discard(mask)
    return {
        "oracle_only": True,
        "feasible": sorted(feasible),
        "max_net": max((net[j] for j in feasible), default=None),
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _, ref, *_ = load_inputs()
    history = {
        s: {w["origin"]: w["cities"] for w in join(parent["publication_proxy"], s)}
        for s in ("initial", "revision")
    }

    def rule(cal: Calendar, w: dict, _unused: dict) -> dict:
        t = w["origin"]
        stage = "initial" if t == w["issued_on"] else "revision"
        old = history[stage].get(t)
        if old is None:
            if t >= "2013-05-12":
                raise ValueError("missing prior window")
            return {
                k: forecast(c["forecast_pct"], (False, False, False), bucket=None)
                for k, c in w["cities"].items()
            }
        at = date.fromisoformat(w["issued_on"])
        m = date.fromisoformat(w["reference_month"] + "-01")
        if cal[m][0] > at:
            raise ValueError("unpublished local price")
        count = breadth(ref, m, at)
        return {
            k: decide(c["forecast_pct"], old[k], cal[m][1][k] > 100, count)
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_pullback_confirmation", rule, focus)
    doc["code_sha256"].update(parent["code_sha256"])
    doc["inputs"][PARENT.name] = PARENT_SHA
    checks = doc["checks"]
    for stage in ("initial", "revision"):
        for name, g in (
            ("primary", doc["publication_proxy"]["primary"]),
            ("external", doc["publication_proxy"]["external"]),
            ("joint", doc["joint"]),
        ):
            for period in ("all", "recent"):
                r = g[stage][period]
                b, n = r["scores"]["B"], r["scores"]["N"]
                checks[f"added_{stage}_{name}_{period}"] = (
                    b["hits"] >= n["hits"] + int(name == "joint" and period == "all")
                    and r["by_truth"]["-1"]["B-X"]["net"] >= 0
                )
    f = doc["joint"]["initial"]["focus"]
    checks["any_two"] = min(f["omit_two"].values()) > 0
    checks["split"] = f["stress"]["split"]["net"] > 0
    checks["transfer"] = all(
        v["net"] > 0 and v["sides"]["1"] >= 0 for v in f["transfer"].values()
    )
    return {
        **doc,
        "passed": all(checks.values()),
        "ceiling": ceiling(doc["publication_proxy"]),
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
