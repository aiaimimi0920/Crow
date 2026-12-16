"""Use the preceding monthly issue of the same kind for both equity clocks."""

from __future__ import annotations

import argparse
import json
from bisect import bisect_left
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_bond_curve import predict, replay
from .city_equity_source import Quotes, load
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .run_city_bond_curve import PRICE, SOURCE, assess
from .run_city_bond_equity import STOCK, combine, fuse
from .run_city_down_scale import joint
from .run_city_equity import BUNDLE
from .run_city_range_equity import absolute
from .run_city_regime import _verified
from .run_city_repeat_warning import path
from .run_city_revision_exit import acceptable

PARENT = OUTPUT_ROOT / "city-bond-equity-20261213-v1.json"
PARENT_SHA = "f07cb9427ccbc5a38d603b7cf078d20f48b9dda45fe396447c7f4b5c666e8384"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BOND_PHASE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "5479f796f837ad9316d4bb3e134013376db537457ec2b3bb22d841a084635626"


def aligned(info: dict, previous: dict, fixed: dict) -> dict:
    def votes(prior: dict) -> dict:
        v = combine(
            {"previous": prior, "current": info["current"]},
            info["spread"],
            info["delay_spread"],
            info["daily_spread"],
        )
        if v is None:
            raise ValueError("unavailable equity history")
        return v

    phase = votes(previous)
    adjacent = info["votes"]["B"]
    return {
        **phase,
        "M": votes(fixed)["B"],
        "A": adjacent,
        "W": adjacent if adjacent == phase["B"] else 0,
    }


def schedule(quotes: Quotes, equity: dict, rates: dict, windows: list) -> dict:
    days = sorted(rates)
    result = {}
    previous = None
    for w in windows:
        at = w["issued_on"]
        if w["curve"] is not None:
            if (
                previous is None
                or str(add_months(date.fromisoformat(previous), 1))[:7] != at[:7]
            ):
                raise ValueError("missing prior monthly issue")
            info = fuse(w["curve"], equity[at], rates, days, at)
            j = bisect_left(quotes.dates, date.fromisoformat(at))
            if info is None or j < 85:
                raise ValueError("missing prior stock window")
            prior = absolute(quotes, date.fromisoformat(previous))
            fixed = absolute(quotes, quotes.dates[j - 21])
            if prior != equity[previous]["current"]:
                raise ValueError("shifted stock calendar")
            result[at] = {
                **info,
                "monthly_issue": previous,
                "monthly": prior,
                "fixed": fixed,
                "votes": aligned(info, prior, fixed),
            }
        previous = at
    return result


def sensitive(ticks: list[int]) -> bool:
    if len(ticks) != 6:
        raise ValueError("missing six-month outcome")
    return prod(2 * x - 1 for x in ticks) <= 2000**6 <= prod(2 * x + 1 for x in ticks)


def precision(cells: list, key: str) -> dict:
    changes = [c for c in cells if c["forecast_sign"][key] != c["forecast_sign"]["N"]]
    solid = [c for c in changes if not c["sensitive"]]
    count = len(changes) - len(solid)
    score = paired(solid, key, "N")
    return {
        "all": paired(changes, key, "N"),
        "solid": score,
        "sensitive": count,
        "worst": score["net"] - count,
    }


def audit(cals: dict, groups: dict, ws: list) -> dict:
    changed = []
    for w in ws:
        end = add_months(date.fromisoformat(w["origin"]).replace(day=1), 6)
        for k, c in w["cities"].items():
            if not c["flip"] and c["forecast_pct"]["A"] == c["forecast_pct"]["N"]:
                continue
            cal = cals[groups[k]]
            ticks = path(cal, k, end, cal[end][0], 6)
            flag = sensitive(ticks)
            if abs((prod(ticks) - 10**18) / 10**16 - c["observed_pct"]) > 1e-10:
                raise ValueError("unmatched six-month outcome")
            changed.append(
                {
                    **c,
                    "origin": w["origin"],
                    "city": k,
                    "sensitive": flag,
                    "ticks": ticks,
                }
            )
    result = {k: precision(changed, k) for k in "BA"}
    for name, b, a in (
        ("both", True, True),
        ("monthly_only", True, False),
        ("adjacent_only", False, True),
    ):
        subset = [
            c
            for c in changed
            if c["flip"] == b
            and (c["forecast_pct"]["A"] != c["forecast_pct"]["N"]) == a
        ]
        result[name] = paired(subset, "B" if b else "A", "N")
    return result


def study(
    parent: dict,
    price: dict,
    rates: dict,
    quotes: Quotes,
    equity: dict,
    stage: str,
    cals: dict,
) -> dict:
    panels = replay(price, rates, stage)
    timing = schedule(quotes, equity, rates, panels["primary"])
    for ws in panels.values():
        for w in ws:
            if w["curve"] is None:
                continue
            curve = timing[w["issued_on"]]
            w["curve"] = curve
            for k, c in w["cities"].items():
                p = c["forecast_pct"]
                w["cities"][k] = {**c, **predict(p["N"], p["I"], curve)}
    out = assess(parent, panels, stage)
    old = {
        (r["origin"], r["city"]): r["forecast_pct"]["B"]
        for r in parent[stage]["actions"]
    }
    if old != {
        (r["origin"], r["city"]): r["forecast_pct"]["A"] for r in out["actions"]
    }:
        raise ValueError("adjacent control differs from parent")
    panels["joint"] = joint(panels, price["groups"])
    out["precision"] = {
        k: audit(cals, price["groups"], panels[k])
        for k in ("primary", "external", "joint")
    }
    out["checks"]["precision"] = all(
        r["B"]["solid"]["net"] > 0 and r["B"]["worst"] >= 0
        for r in out["precision"].values()
    )
    out["without"] = {
        k: paired(
            [
                c
                for c in out["actions"]
                if c["flip"] and not c["origin"].startswith(exclude)
            ],
            "B",
            "N",
        )
        for k, exclude in (("july", "2015-07"), ("years", ("2015", "2021")))
    }
    out["checks"]["without"] = all(x["net"] > 0 for x in out["without"].values())
    out["passed"] = all(out["checks"].values())
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**parent["code_sha256"], **parent["sources"]}.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)

    def read(name: str) -> dict:
        return json.loads(_verified(OUTPUT_ROOT / name, parent["inputs"][name]))

    quotes, _ = load(BUNDLE)
    _, _, cals, _, _ = load_inputs()
    price = read(PRICE)
    rates = read(SOURCE.name)["rates"]
    equity = read(STOCK)["calendar"]
    results = {
        s: study(parent, price, rates, quotes, equity, s, cals)
        for s in ("initial", "revision")
    }
    changes = [
        {(x["origin"], x["city"]) for x in r["actions"] if x["flip"]}
        for r in results.values()
    ]
    file = "scripts/analysis/run_city_bond_phase.py"
    return {
        **parent,
        "kind": "city_bond_phase_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        **results,
        "same_origin": len(changes[0] & changes[1]),
        "passed": all(r["passed"] for r in results.values())
        and all(acceptable(r, False) for r in parent["extra"].values()),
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
