"""Symmetric pullback protection measured separately from the prior rebound rule."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from itertools import combinations
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_barometer import BASKET
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .run_city_broad_winter import broad, subset
from .run_city_cycle_stress import breakdown
from .run_city_isolated_rebound import PANELS, peers, votes
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_ISOLATED_PULLBACK_PROTOCOL_20261213.md"
PROTOCOL_SHA = "6efe0c55b61cd3d681474d9b8114e54c7aeb9d8cab760e7f4869da5fa0dcf2ce"
PARENT = OUTPUT_ROOT / "city-isolated-rebound-20261213-v1.json"
PARENT_SHA = "35f87846e0667dfc6dded0ec4aaeff51ac559a517ae58685bb8a105188dcae5c"


def regime(ref: Calendar, m: date, at: date) -> int:
    history = [add_months(m, j) for j in range(-22, 1)]
    if history[0] < date(2013, 1, 1):
        return 0
    if any(ref[h][0] > at for h in history):
        raise ValueError("unavailable price input")
    rates = [[round(ref[h][1][k] * 10) for h in history] for k in BASKET]
    positive = []
    negative = []
    for i in range(12):
        products = [prod(r[i : i + 12]) for r in rates]
        positive.append(sum(1 << j for j, x in enumerate(products) if x > 1000**12))
        negative.append(sum(1 << j for j, x in enumerate(products) if x < 1000**12))
    return int(broad(positive)) - int(broad(negative))


def decide(f: dict, k: str, market: int, annual: int, pool: dict) -> dict:
    x = f["B"]
    eligible = direction(x) == -market and market != 0 and x == f["Z"] == f["D"]
    local = (annual - 1000**12) * market > 0
    minority = {}
    for name, g in pool.items():
        others = [v for city, v in g.items() if city != k]
        minority[name] = 2 * others.count(-market) < len(others)
    narrow = eligible and minority.get("main", False)
    activate = narrow and local
    return forecast(
        f,
        (activate, narrow and (local or market > 0), activate and market < 0),
        market=market,
        minority=minority,
        aligned=eligible and local,
    )


def summarize(ws: list[dict]) -> dict:
    cells = [c for w in ws for c in w["cities"].values()]
    years = {
        y: subset([w for w in ws if w["origin"][:4] == y])
        for y in sorted({w["origin"][:4] for w in ws})
    }
    full = subset(ws)
    omit = {
        a + "/" + b: full["B"]["net"] - years[a]["B"]["net"] - years[b]["B"]["net"]
        for a, b in combinations(years, 2)
    }
    variants = {}
    for name in PANELS:
        selected = [c for c in cells if c["aligned"] and c["minority"].get(name)]
        net = {
            str(s): sum(c["market"] * s for c in selected if c["observed_sign"] == s)
            for s in (-1, 1)
        }
        variants[name] = {"n": len(selected), "net": sum(net.values()), "sides": net}

    def delta(rows: list[dict]) -> dict:
        cs = [c for w in rows for c in w["cities"].values()]
        return {k: paired(cs, k, "N") for k in "BM"}

    return {
        "years": years,
        "omit_two": omit,
        "all": full,
        "weak": subset(ws[-52:-4]),
        "recent": subset(ws[-70:]),
        "cities": {k: subset(ws, (k,)) for k in TRAIN_CITIES},
        "transfer": variants,
        "stress": breakdown(ws, "X"),
        "extra": delta(ws),
        "extra_recent": delta(ws[-70:]),
        "rising": [
            w["origin"] for w in ws if next(iter(w["cities"].values()))["market"] > 0
        ],
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _, ref, *_ = load_inputs()
    groups = {
        stage: peers(parent["publication_proxy"], stage)
        for stage in ("initial", "revision")
    }

    def rule(cal: Calendar, w: dict, _unused: dict) -> dict:
        t = w["origin"]
        stage = "initial" if t == w["issued_on"] else "revision"
        at = date.fromisoformat(w["issued_on"])
        m = date.fromisoformat(w["reference_month"] + "-01")
        market = regime(ref, m, at)
        if not market:
            return {
                k: decide(c["forecast_pct"], k, 0, 0, {})
                for k, c in w["cities"].items()
            }
        history = [add_months(m, j) for j in range(-11, 1)]
        if any(cal[h][0] > at for h in history):
            raise ValueError("unavailable local observation")
        pool = votes(groups[stage][t], w)
        return {
            k: decide(
                c["forecast_pct"],
                k,
                market,
                prod(round(cal[h][1][k] * 10) for h in history),
                pool,
            )
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_isolated_pullback", rule, summarize)
    for name, p in doc["publication_proxy"].items():
        for stage, group in p.items():
            previous = parent["publication_proxy"][name][stage]["windows"]
            for w, u in zip(group["windows"], previous, strict=True):
                if w["origin"] != u["origin"] or any(
                    c["forecast_pct"]["N"] != u["cities"][k]["forecast_pct"]["B"]
                    for k, c in w["cities"].items()
                ):
                    raise ValueError("changed rebound protection")
    doc["code_sha256"].update(parent["code_sha256"])
    doc["inputs"][PARENT.name] = PARENT_SHA
    f = doc["joint"]["initial"]["focus"]
    checks = doc["checks"]
    checks["any_two"] = min(f["omit_two"].values()) > 0
    checks["split"] = f["stress"]["split"]["net"] > 0
    checks["transfer"] = all(
        v["net"] > 0 and v["sides"]["1"] >= 0 for v in f["transfer"].values()
    )
    checks["added"] = f["extra"]["B"]["gained"] > 0 and all(
        g["initial"][period]["scores"]["B"]["hits"]
        >= g["initial"][period]["scores"]["N"]["hits"]
        for g in (
            doc["joint"],
            doc["publication_proxy"]["primary"],
            doc["publication_proxy"]["external"],
        )
        for period in ("all", "recent")
    )
    return {**doc, "passed": all(checks.values())}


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
