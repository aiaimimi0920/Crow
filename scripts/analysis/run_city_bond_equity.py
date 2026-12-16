"""Reconcile withdrawn equity support with changes in the sovereign term spread."""

from __future__ import annotations

import argparse
import json
from bisect import bisect_left
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_bond_curve import predict, replay, signals, snapshot
from .city_equity_source import load
from .city_reversal_metrics import paired
from .run_city_bond_curve import PRICE, SOURCE, assess
from .run_city_equity import BUNDLE
from .run_city_equity_clock import PACE, clocks
from .run_city_regime import _verified
from .run_city_revision_exit import acceptable

PARENT = OUTPUT_ROOT / "city-bond-curve-20261213-v1.json"
PARENT_SHA = "def8149616867d014ed8af5836d33f5a9272c81603bdf06f7059d8d911a22b94"
STOCK = "city-equity-clock-20261213-v1.json"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BOND_EQUITY_PROTOCOL_20261213.md"
PROTOCOL_SHA = "d944127eb51dcf2cf07f821f4dc66d99b834b4ca8fb353b157c89ecd09d05c61"


def combine(stock: dict, spread: int, lag: int, daily: int) -> dict | None:
    old, now = stock["previous"], stock["current"]
    if not old or not now:
        return None
    before = old["broad"] if old["broad"] == old["realty"] else 0
    loss = before if not now["broad"] == now["realty"] == before else 0
    return {
        "B": loss if spread == loss else 0,
        "M": before,
        "A": loss,
        "W": before if spread == before else 0,
        "delay": loss if lag == loss else 0,
        "daily": loss if daily == loss else 0,
    }


def fuse(curve: dict, stock: dict, rates: dict, days: list, at: str) -> dict | None:
    stop = bisect_left(days, at)
    if (
        stop < 84
        or curve["latest"] != days[stop - 1]
        or curve["prior"] != days[stop - 64]
    ):
        raise ValueError("unpaired bond dates")
    delayed = snapshot(rates, days, days[stop - 5])
    lag = delayed["votes"]["W"] if delayed else 0
    x, y = (rates[curve[k]] for k in ("latest", "prior"))
    daily = signals([x[j] - y[j] for j in (2, 5, 7)])["W"]
    spread = curve["votes"]["W"]
    votes = combine(stock, spread, lag, daily)
    if votes is None:
        return None
    if not (
        stock["previous"]["stop"] < stock["previous_issue"] < at
        and stock["current"]["stop"] < at
    ):
        raise ValueError("contemporaneous equity data")
    return {
        **curve,
        "votes": votes,
        "spread": spread,
        "delay_spread": lag,
        "daily_spread": daily,
        "previous_issue": stock["previous_issue"],
        "previous": stock["previous"],
        "current": stock["current"],
    }


def study(parent: dict, price: dict, rates: dict, equity: dict, stage: str) -> dict:
    panels = replay(price, rates, stage)
    days = sorted(rates)
    for ws in panels.values():
        for w in ws:
            at = w["issued_on"]
            if w["curve"] is None:
                continue
            curve = fuse(w["curve"], equity["calendar"][at], rates, days, at)
            w["curve"] = curve
            for k, c in w["cities"].items():
                p = c["forecast_pct"]
                w["cities"][k] = {**c, **predict(p["N"], p["I"], curve)}
    out = assess(parent, panels, stage)
    new = {(c["origin"], c["city"]): c for c in out["actions"] if c["flip"]}
    old = {(c["origin"], c["city"]): c for c in equity[stage]["actions"] if c["flip"]}
    both = new.keys() & old.keys()
    if any(
        new[k]["forecast_sign"]["B"] != old[k]["forecast_sign"]["B"]
        or new[k]["observed_pct"] != old[k]["observed_pct"]
        for k in both
    ):
        raise ValueError("inconsistent stock overlap")
    out["overlap"] = {
        "shared": paired([c for k, c in new.items() if k in both], "B", "N"),
        "only_bond_equity": paired(
            [c for k, c in new.items() if k not in old], "B", "N"
        ),
        "only_equity_clock": paired(
            [c for k, c in old.items() if k not in new], "B", "N"
        ),
    }
    out["without"] = {
        k: paired(
            [c for c in new.values() if not c["origin"].startswith(exclude)], "B", "N"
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

    equity = read(STOCK)
    quotes, _ = load(BUNDLE)
    if clocks(quotes, read(PACE)["publication_proxy"]["primary"]) != equity["calendar"]:
        raise ValueError("unmatched CNI windows")
    price = read(PRICE)
    rates = read(SOURCE.name)["rates"]
    results = {
        s: study(parent, price, rates, equity, s) for s in ("initial", "revision")
    }
    changes = [
        {(x["origin"], x["city"]) for x in r["actions"] if x["flip"]}
        for r in results.values()
    ]
    file = "scripts/analysis/run_city_bond_equity.py"
    return {
        **parent,
        "kind": "city_bond_equity_v1",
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
