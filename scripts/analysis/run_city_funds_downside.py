"""Separate two already observed downside alerts and stress-test their union."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from itertools import combinations

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_buyer_funds import advance_gate
from .run_city_cycle_stress import breakdown
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_FUNDS_DOWNSIDE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "275417d8a4102571db040164d02aedb6bc1856e5ce25047d08c76ac516c712e2"
PARENT = OUTPUT_ROOT / "city-funds-momentum-20261213-v1.json"
PARENT_SHA = "7b60a8ff84e93c2d286784aafdd25b8ba087a77fed93c6ae43c89899e9d31f6f"


def decide(f: dict, old: dict) -> dict:
    x = f["B"]
    if old["X"] != x or any(old[k] != f[k] for k in "UQTDZ"):
        raise ValueError("different baseline")
    protected = old["N"] != x
    funds = not protected and direction(x) > 0 and old["B"] != x
    if protected and old["B"] != old["N"]:
        raise ValueError("overlapping revisions")
    if (protected or funds) and (
        direction(x) <= 0 or old["B"] != -x / 2 or x != f["Z"] or x != f["D"]
    ):
        raise ValueError("inconsistent alert")
    return forecast(f, (protected or funds, funds, protected))


def first(ws: list[dict]) -> dict:
    active: set[str] = set()
    rows: list[dict] = []
    for w in ws:
        triggered = {
            k
            for k, c in w["cities"].items()
            if c["forecast_pct"]["B"] != c["forecast_pct"]["X"]
        }
        rows.extend(w["cities"][k] for k in sorted(triggered - active))
        active = triggered
    return paired(rows, "B", "X")


def summarize(ws: list[dict]) -> dict:
    def subset(group: list[dict]) -> dict:
        cs = [c for w in group for c in w["cities"].values()]
        return {k: paired(cs, k, "X") for k in "BMN"}

    by_year = {
        y: subset([w for w in ws if w["origin"][:4] == y])
        for y in sorted({w["origin"][:4] for w in ws})
    }
    full = subset(ws)
    worst = min(
        full["B"]["net"] - a["B"]["net"] - b["B"]["net"]
        for a, b in combinations(by_year.values(), 2)
    )
    city = {k: paired([w["cities"][k] for w in ws], "B", "X") for k in ws[0]["cities"]}
    return {
        "first": first(ws),
        "by_year": by_year,
        "all": full,
        "weak": subset(ws[-52:-4]),
        "eras": {
            a: subset([w for w in ws if a <= w["origin"][:4] < b])
            for a, b in (("2013", "2017"), ("2017", "2022"), ("2022", "2027"))
        },
        "cities": city,
        "worst_city_omitted": full["B"]["net"] - max(v["net"] for v in city.values()),
        "stress": breakdown(ws, "X"),
        "worst_two_omitted": worst,
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    prior_calls = {
        (w["origin"], w["issued_on"], w["reference_month"], k): c["forecast_pct"]
        for p in parent["publication_proxy"].values()
        for group in p.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }

    def rule(_cal: Calendar, w: dict, _unused: dict) -> dict:
        return {
            k: decide(
                c["forecast_pct"],
                prior_calls[w["origin"], w["issued_on"], w["reference_month"], k],
            )
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_funds_downside", rule, summarize)
    doc["code_sha256"].update(parent["code_sha256"])
    doc["inputs"][PARENT.name] = PARENT_SHA
    checks = doc["checks"]
    for stage, g in doc["joint"].items():
        focus = g["focus"]
        panels = {
            name: paired(
                [c for w in p[stage]["windows"][-156:] for c in w["cities"].values()],
                "B",
                "X",
            )
            for name, p in doc["publication_proxy"].items()
        }
        focus["panels"] = panels
        focus["worst_panel_omitted"] = focus["all"]["B"]["net"] - max(
            v["net"] for v in panels.values()
        )
        for key in ("worst_panel_omitted", "worst_city_omitted", "worst_two_omitted"):
            checks[stage + "_" + key] = focus[key] > 0
        checks[stage + "_split"] = focus["stress"]["split"]["net"] > 0
        for name in ("primary", "external", "joint"):
            stats = g if name == "joint" else doc["publication_proxy"][name][stage]
            for period in ("all", "recent"):
                checks[f"{name}_{stage}_{period}_funds"] = advance_gate(
                    stats[period], stage
                )
    annual = doc["joint"]["initial"]["focus"]["by_year"]
    checks["additional_years"] = all(
        sum(v["B"]["net"] - v["N"]["net"] for y, v in annual.items() if y not in pair)
        > 0
        for pair in combinations(annual, 2)
    )
    return {
        **doc,
        "funds_available_at": parent["funds_available_at"],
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
