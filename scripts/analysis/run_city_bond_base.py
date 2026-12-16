"""Separate the effects of rolling the base close and adding the latest close."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_bond_curve import predict, replay
from .city_equity_source import Quotes, load
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .run_city_bond_curve import PRICE, SOURCE, assess
from .run_city_bond_phase import audit
from .run_city_down_scale import joint
from .run_city_equity import BUNDLE
from .run_city_regime import _verified
from .run_city_revision_exit import acceptable

PARENT = OUTPUT_ROOT / "city-bond-phase-20261213-v1.json"
PARENT_SHA = "0c7bbbf20ee587aa3f110a4c268b67406c3736c3c3570cae8db1cbb294811e0f"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BOND_BASE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "64b929b0d5b07d9190224d34a788484ee68c19cf54e16da5edeb1b6237fc332b"


def cross(a: tuple, b: tuple, c: tuple, d: tuple, votes: dict) -> dict:
    def support(start: tuple, stop: tuple) -> int:
        signs = {(v > u) - (v < u) for u, v in zip(start, stop, strict=True)}
        return signs.pop() if len(signs) == 1 else 0

    before = support(a, b)
    if any(
        v and (v != before or support(c, d) == v)
        for v in (votes["B"], votes["delay"], votes["daily"])
    ):
        raise ValueError("unreproduced withdrawal")
    keep = before != 0 and support(a, d) == before
    rolled = before != 0 and support(c, b) != before
    old = votes["B"]
    return {
        "cross": f"price_{int(keep)}_base_{int(rolled)}",
        "votes": {
            "B": old if keep else 0,
            "M": 0 if keep else old,
            "A": old,
            "W": old if keep and rolled else 0,
            "delay": votes["delay"] if keep else 0,
            "daily": votes["daily"] if keep else 0,
        },
    }


def window(row: dict, quotes: Quotes) -> dict:
    a, b, c, d = [
        date.fromisoformat(row[k][edge])
        for k in ("monthly", "current")
        for edge in ("start", "stop")
    ]
    if (
        not a
        < c
        < b
        < date.fromisoformat(row["monthly_issue"])
        <= d
        < date.fromisoformat(row["issued_on"])
    ):
        raise ValueError("unavailable or misordered closes")
    return cross(*(quotes.daily[x] for x in (a, b, c, d)), row["votes"])


def study(
    parent: dict, price: dict, rates: dict, quotes: Quotes, stage: str, cals: dict
) -> dict:
    panels = replay(price, rates, stage)
    timeline = {w["origin"]: w for w in parent[stage]["history"]}
    change = {t: window(w, quotes) for t, w in timeline.items()}
    for ws in panels.values():
        for w in ws:
            if w["curve"] is None:
                continue
            t = w["origin"]
            if (
                timeline[t]["issued_on"] != w["issued_on"]
                or timeline[t]["latest"] != w["curve"]["latest"]
            ):
                raise ValueError("different release clock")
            w["curve"] = {**w["curve"], **change[t]}
            for k, c in w["cities"].items():
                p = c["forecast_pct"]
                w["cities"][k] = {**c, **predict(p["N"], p["I"], w["curve"])}
    out = assess(parent, panels, stage)
    old = {
        (r["origin"], r["city"]): r["forecast_pct"]["B"]
        for r in parent[stage]["actions"]
    }
    if old != {
        (r["origin"], r["city"]): r["forecast_pct"]["A"] for r in out["actions"]
    }:
        raise ValueError("monthly control mismatch")
    pool = [
        c for c in out["actions"] if c["forecast_pct"]["A"] != c["forecast_pct"]["N"]
    ]
    out["cells"] = {
        key: paired([c for c in pool if change[c["origin"]]["cross"] == key], "A", "N")
        for key in (
            "price_0_base_0",
            "price_0_base_1",
            "price_1_base_0",
            "price_1_base_1",
        )
    }
    panels["joint"] = joint(panels, price["groups"])
    out["precision"] = {
        k: audit(cals, price["groups"], panels[k])["B"]
        for k in ("primary", "external", "joint")
    }
    out["checks"]["precision"] = all(
        r["solid"]["net"] > 0 and r["worst"] >= 0 for r in out["precision"].values()
    )
    out["without"] = {
        k: paired(
            [c for c in pool if c["flip"] and not c["origin"].startswith(exclude)],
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
    results = {
        s: study(parent, price, rates, quotes, s, cals) for s in ("initial", "revision")
    }
    changes = [
        {(x["origin"], x["city"]) for x in r["actions"] if x["flip"]}
        for r in results.values()
    ]
    file = "scripts/analysis/run_city_bond_base.py"
    return {
        **parent,
        "kind": "city_bond_base_v1",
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
