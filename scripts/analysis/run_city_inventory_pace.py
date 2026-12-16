"""Test robust loss of local momentum before the first flat monthly print."""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_credit import schedule, signal
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_buyer_funds import latest
from .run_city_credit import AS_OF, CREDIT, CREDIT_SHA
from .run_city_funds_downside import summarize
from .run_city_funds_momentum import FIELDS, changes
from .run_city_inventory_bounds import audit, collect
from .run_city_inventory_brake import frozen
from .run_city_inventory_cover import SOURCE, SOURCE_SHA, gates
from .run_city_inventory_precision import ballot, pool
from .run_city_rebound_fade import histories
from .run_city_regime import _verified

PRECISION = OUTPUT_ROOT / "city-inventory-precision-20261213-v1.json"
PRECISION_SHA = "d7f1464d11090ad1e00d2f0ae10ab25f98f0e37c9914b50b0c17b4801e3b51c4"
BOUNDS = OUTPUT_ROOT / "city-inventory-bounds-20261213-v1.json"
BOUNDS_SHA = "605eb6c0295c4ef171f7ce94a07eee33a1abcb5213204f04bbd166eaaedad20b"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_INVENTORY_PACE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "90d562de65a6bbf5422d2f9dd0b38b0e6787c9f29abbd33ce194ac84808a5cfc"
PARENT = OUTPUT_ROOT / "city-inventory-credit-20261213-v1.json"
PARENT_SHA = "75e392fcb58549465ce69b808a3f3a9c36fca021b3f5626495d22f3ced52243f"


def fading(ticks: list[int]) -> bool:
    if len(ticks) != 4:
        raise ValueError("need current month and three prior months")
    return (2 * ticks[-1] + 1) ** 3 < prod(2 * v - 1 for v in ticks[:-1])


def decide(
    f: dict,
    old: dict,
    resale: list[int],
    new: list[int],
    broad: bool,
    gap: int | None,
    falling: bool,
    loan: int,
) -> dict:
    x = f["B"]
    prior = old["B"] != x
    if (
        old["X"] != x
        or any(old[j] != f[j] for j in "UQTDZ")
        or (prior and (old["B"] != -x / 2 or x <= 0 or x != f["Z"] or x != f["D"]))
    ):
        raise ValueError("inconsistent credit benchmark")
    eligible = (
        not prior
        and direction(x) > 0
        and x == f["Z"] == f["D"]
        and bool(resale)
        and resale[-1] > 1000
    )
    protected = gap is not None and gap < -1 and loan == 1
    funds = (
        eligible
        and falling
        and not protected
        and all(direction(f[k]) > 0 for k in "UQT")
    )
    brake = eligible and gap is not None and gap > 1 and broad
    branch = (
        "both" if funds and brake else "funds" if funds else "brake" if brake else None
    )
    resale_only = branch is not None and fading(resale)
    both = resale_only and fading(new)
    return forecast(f, (prior or both, prior or resale_only, prior), branch=branch)


def focus(ws: list[dict]) -> dict:
    def subset(group: list[dict]) -> dict:
        return {key: paired(group, key, "N") for key in "BM"}

    cells = [c for w in ws for c in w["cities"].values() if c["branch"]]
    return {
        **summarize(ws),
        "routes": {
            name: subset([c for c in cells if c["branch"] == name])
            for name in ("funds", "brake", "both")
        },
        "outside_two": subset(
            [
                c
                for w in ws
                if w["origin"][:4] not in ("2014", "2021")
                for c in w["cities"].values()
            ]
        ),
    }


def events(doc: dict) -> None:
    for stage, g in doc["joint"].items():
        diagnostics = {}
        for name, p in doc["publication_proxy"].items():
            diagnostics[name] = [
                e
                for e in collect(p[stage]["windows"], histories()[name])
                if e["control"] == "N"
            ]
        group = [
            e
            for group in diagnostics.values()
            for e in group
            if e["origin"] >= g["all"]["first"]
        ]
        info = audit(group, g["all"]["n"])
        if info["net"] != g["all"]["pairs"]["B-N"]["net"]:
            raise ValueError("changed event totals")
        gains = sorted((r["net"] for r in info["events"]), reverse=True)
        info["after_two"] = info["net"] - sum(max(0, n) for n in gains[:2])
        g["focus"]["events"] = info
        doc["checks"][stage + "_after_two"] = info["after_two"] > 0


def build() -> dict:
    inputs = (
        (PARENT, PARENT_SHA),
        (BOUNDS, BOUNDS_SHA),
        (PRECISION, PRECISION_SHA),
        (SOURCE, SOURCE_SHA),
    )
    docs = [json.loads(_verified(path, h)) for path, h in inputs]
    for doc in docs:
        for file, h in doc["code_sha256"].items():
            _verified(ROOT / file, h)
        for file, h in doc["inputs"].items():
            _verified(OUTPUT_ROOT / file, h)
    parent, _, _, source = docs
    old = frozen(parent)
    records = source["sources"]
    public = schedule(
        json.loads(_verified(CREDIT, CREDIT_SHA))["sources"], AS_OF, "publication_proxy"
    )

    def rule(cal: Calendar, w: dict, data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        end = date.fromisoformat(m + "-01")
        if str(cal[end][0]) > issued or issued >= min(
            parent["credit_first_available_day"], source["input_available_at"][:10]
        ):
            raise ValueError("changed input visibility")
        months = [add_months(end, j) for j in range(-5, 1)]
        group = pool(cal, months, data, issued)
        trend = changes(records, t, issued)
        falling = all(trend.get(k) == -1 for k in FIELDS)
        loan = signal(public, date.fromisoformat(issued) - timedelta(days=1))["sign"]
        r = latest(records, t, issued)
        gap = (
            None
            if r is None or r["unsold_yoy_tenths"] is None
            else r["unsold_yoy_tenths"] - r["residential_yoy_tenths"]
        )
        out = {}
        for k, c in w["cities"].items():
            key = (t, issued, m, k)
            peers = [v[1] for city, v in group.items() if city != k]
            broad = (
                bool(peers)
                and 4 * sum(peers) >= 3 * len(peers)
                and ballot(cal, months, data, k)[1]
            )
            ticks = [round(cal[j][1][k] * 10) for j in months[-4:]] if group else []
            new = (
                [data[str(j)[:7]]["ticks"][k][0] for j in months[-4:]] if group else []
            )
            out[k] = decide(
                c["forecast_pct"], old[key], ticks, new, broad, gap, falling, loan
            )
        return out

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_inventory_pace", rule, focus)
    events(doc)
    for (artifact, h), ancestor in zip(inputs, docs, strict=True):
        doc["code_sha256"].update(ancestor["code_sha256"])
        doc["inputs"][artifact.name] = h
    doc["inputs"][CREDIT.name] = CREDIT_SHA
    doc["inventory_available_at"] = source["input_available_at"]
    doc["credit_first_available_day"] = parent["credit_first_available_day"]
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
