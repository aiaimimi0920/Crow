"""Strict opposing credit-intensity test and post-score availability controls."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from itertools import product

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_contract_finance import volume
from .city_dual_study import build as replay
from .run_city_buyer_funds import advance_gate
from .run_city_contract_finance import START, contracts, decide
from .run_city_contract_finance import focus as overview
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CONTRACT_DILUTION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "22692c5d7e98f05d175f3837e6827207a3594c0d38be7a002dbca1a6a6d05470"
PARENT = OUTPUT_ROOT / "city-contract-finance-20261213-v1.json"
PARENT_SHA = "81f21957f2103016d27f0d8a40e40965168b5f896ea2fe84c1ff71140ed884f7"


def classify(v: list | None, loan: dict) -> dict:
    if not v or loan["state"] != "usable":
        return {"category": "missing", "strict": False, "signed": False}
    old, new = v
    a, b = loan["before"], loan["after"]
    # A negative numerator reverses which end of the denominator is adverse.
    lower = old[1] if a[0] >= 0 else old[0]
    upper = new[0] if b[1] >= 0 else new[1]
    falling = b[1] * lower < a[0] * upper
    rising = new[0] * old[2] > old[1] * new[2]
    if a[1] < 0:
        category = "previous_negative"
    elif b[1] < 0:
        category = "current_negative"
    elif min(a[0], b[0]) <= 0:
        category = "near_zero"
    elif falling:
        category = "diluted"
    elif b[0] * old[0] > a[1] * new[1]:
        category = "stronger"
    else:
        category = "overlap"
    return {
        "category": category,
        "signed": rising and falling,
        "strict": rising and category == "diluted",
    }


def reverse(info: dict, direct: list | None) -> dict:
    loan = info["loan"]
    r = classify(info["units"], loan)
    if info["votes"].get("B") and r["category"] != "stronger":
        raise ValueError("unreproduced positive control")
    votes = {
        "volume": info["votes"]["volume"],
        "paired": info["votes"]["paired"],
        "M": info["votes"].get("M", False),
        "B": r["strict"],
        "finance": r["category"] == "diluted",
        "complete": r["strict"] and loan["complete"],
        "direct": classify(direct, loan)["strict"],
    }
    return {**info, **r, "votes": votes}


def shifts(y: list[int], mask: list[bool]) -> list[tuple[int, int]]:
    if len(y) != len(mask):
        raise ValueError("unmatched controls")
    results = []
    for j in range(len(y)):
        group = [v for i, v in enumerate(y) if mask[i - j]]
        results.append((sum(map(abs, group)), sum(group)))
    return results or [(0, 0)]


def compare(a: list, b: list, matched: bool) -> dict:
    nets = [
        x[1] + y[1]
        for x, y in product(a, b)
        if not matched or (x[0], y[0]) == (a[0][0], b[0][0])
    ]
    return {
        "n": len(nets),
        "actual": nets[0],
        "at_least": sum(v >= nets[0] for v in nets),
        "maximum": max(nets),
    }


def focus(ws: list[dict]) -> dict:
    out = overview(ws)
    availability, values = [], []
    for city, local in out["local"].items():
        # The parent also measures total credit acceleration, not a dilution arm.
        for group in local.values():
            del group["calls"]["total"], group["net"]["total"]
        rows = [w for w in ws if w["origin"] >= START]
        cells = [w["cities"][city] for w in rows]
        if len(rows) != 33 or not all(c["observed_sign"] for c in cells):
            raise ValueError("review placebo clock")
        controls = [
            c["observed_sign"] if c["eligible"] and c["local"]["votes"]["volume"] else 0
            for c in cells
        ]
        mask = [c["local"]["loan"]["state"] == "usable" for c in cells]
        pool = [
            (w["origin"], c["observed_sign"], c["local"])
            for w, c in zip(rows, cells, strict=True)
            if c["eligible"] and c["local"]["votes"]["M"]
        ]
        availability.append(shifts(controls, mask))
        values.append(
            shifts([y for _, y, _ in pool], [r["strict"] for _, _, r in pool])
        )
        local["pool"] = [(t, y, r["category"], r["signed"]) for t, y, r in pool]
        local["signed_net"] = sum(y for _, y, r in pool if r["signed"])
        local["value_control"] = compare(values[-1], [(0, 0)], True)
        net = local["all"]["net"]
        if availability[-1][0][1] != net["M"] or values[-1][0][1] != net["B"]:
            raise ValueError("misaligned control")
    out["placebo"] = {
        "availability": compare(*availability, False),
        "same_count": compare(*availability, True),
        "value": compare(*values, True),
    }
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for path, digest in {**parent["sources"], **parent["code_sha256"]}.items():
        _verified(ROOT / path, digest)
    for path, digest in parent["inputs"].items():
        _verified(OUTPUT_ROOT / path, digest)
    data = contracts.observations()
    old = {
        (w["origin"], w["issued_on"], w["reference_month"], k): c
        for panel in parent["publication_proxy"].values()
        for group in panel.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        t, at, m = w["origin"], w["issued_on"], w["reference_month"]
        first = date.fromisoformat(t).replace(day=1)
        months = [add_months(first, i) for i in range(-8, -1)]
        result = {}
        for city, c in w["cities"].items():
            prior = old.pop((t, at, m, city))
            info = prior["local"]
            if info:
                info = reverse(info, volume(data[city], months, at, True))
            call = decide(c["forecast_pct"], prior, info)
            if call["forecast_pct"]["M"] != prior["forecast_pct"]["M"]:
                raise ValueError("unmatched volume control")
            result[city] = call
        return result

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_contract_dilution", rule, focus)
    if old:
        raise ValueError("unused histories")
    events(doc)
    for field in ("inputs", "code_sha256"):
        doc[field].update(parent[field])
    doc["inputs"][PARENT.name] = PARENT_SHA
    for key in parent:
        if "available" in key or key in ("contracts_checked_on", "sources"):
            doc[key] = parent[key]
    for stage, group in doc["joint"].items():
        for city, local in group["focus"]["local"].items():
            net = local["all"]["net"]
            control = local["value_control"]
            doc["checks"][f"{stage}_{city}"] = (
                net["B"] > max(0, net["M"])
                and local["all"]["drop_best"] > 0
                and local["earlier"]["net"]["B"] > 0
                and 20 * control["at_least"] <= control["n"]
            )
        for key in ("primary", "external", "joint"):
            p = group if key == "joint" else doc["publication_proxy"][key][stage]
            for period in ("all", "recent"):
                doc["checks"][f"{key}_{stage}_{period}_gain"] = advance_gate(
                    p[period], "initial"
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
