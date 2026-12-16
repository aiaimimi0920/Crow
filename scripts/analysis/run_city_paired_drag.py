"""Check if declines across matched size bands contradict a local upside call."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_paired_bands import ORDERS, calendar
from .city_reversal_metrics import paired
from .run_city_down_scale import joint
from .run_city_paired_bands import SOURCE, criteria, keep, replay
from .run_city_regime import _verified
from .run_city_registered_gz import PRICE, summary
from .run_city_revision_consensus import stability
from .run_city_revision_exit import acceptable

PARENT = OUTPUT_ROOT / "city-paired-bands-20261213-v1.json"
PARENT_SHA = "97a5170c6bf9e8d59f7cd2087eb815b3df121102f7153e7cfb2384085c75ee37"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PAIRED_DRAG_PROTOCOL_20261213.md"
PROTOCOL_SHA = "cedccc25bfc403e6837fe45a9e040eb3359e420fce8a822d9af2c85d57e5aa17"


def falling(values: list[int]) -> bool:
    if len(values) != 3:
        raise ValueError("incomplete quarter")
    return prod(values) < 10**9


def votes(old: list, new: list, city: list, home: list) -> dict:
    a = [falling(list(v)) for v in zip(*old, strict=True)]
    b = [falling(list(v)) for v in zip(*new, strict=True)]
    coupled = [i for i in range(3) if a[i] and b[i]]
    flags = {
        key: sum(a[i] and b[int(j)] for i, j in enumerate(key)) >= 2 for key in ORDERS
    }
    flags.update(
        B=len(coupled) >= 2,
        M=falling(city) and falling(home),
        A=min(sum(a), sum(b)) >= 2,
        old=sum(a) >= 2,
        new=sum(b) >= 2,
        W=len(coupled) >= 2
        and all(max(old[-1][i], new[-1][i]) <= 1000 for i in coupled),
    )
    return flags


def predict(
    k: str, n: float, local: float, others: int, prices: list, history: list
) -> dict:
    eligible = n > 0 and local > 0 and others >= 26
    old = [r["old"][k] for r in history]
    new = [r["new"].get(k) for r in history]
    home = [r["overall"][k] for r in history]
    valid = all(row and None not in row for row in old + new)
    if len(history) != 3 or len(prices) != 3:
        raise ValueError("incomplete observations")
    f = votes(old, new, prices, home) if eligible and valid else {}
    pct = {q: -n / 2 if f.get(q) else n for q in (*ORDERS, *"BMAW", "old", "new")}
    pct.update(N=n, I=local, H=n / 2 if f.get("B") else n)
    out = {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
        "flip": bool(f.get("B")),
        "roll": bool(f.get("M")),
        "eligible": eligible,
        "complete": valid,
    }
    if any(f.values()):
        out["evidence"] = {
            "old": old,
            "new": new,
            "home": home,
            "city": prices,
            "others": others,
        }
    return out


def diagnostics(ws: list[dict]) -> dict:
    eligible = [c for w in ws for c in w["cities"].values() if c["eligible"]]
    cs = [c for c in eligible if c["complete"]]
    return {
        "eligible": len(eligible),
        "valid": len(cs),
        "missed_falls": sum(c["observed_sign"] < 0 for c in cs),
        "permutations": {p: paired(cs, p, "N") for p in ORDERS},
        "contrasts": {p: paired(cs, p, "N") for p in ("old", "new", "M", "W", "A")},
        "only_paired": paired([c for c in cs if c["flip"] and not c["roll"]], "B", "N"),
        "only_aggregate": paired(
            [c for c in cs if c["roll"] and not c["flip"]], "M", "N"
        ),
    }


def study(parent: dict, price: dict, cal: dict, stage: str) -> dict:
    # Reuse the checked schedule, unchanged N, L and leave-one-city-out counts only.
    panels = replay(price, cal, stage)
    panels.pop("joint")
    for group, ws in panels.items():
        original = price["publication_proxy"][group]["windows"]
        for w, raw in zip(ws, original, strict=True):
            t = w["origin"]
            early = t < "2013-05"
            init = stage == "initial"
            month = add_months(date.fromisoformat(t), -2 if init else -1)
            history = (
                []
                if early
                else [cal[str(add_months(month, i))[:7]] for i in (-2, -1, 0)]
            )
            if any(r["public"] > w["issued_on"] for r in history):
                raise ValueError("premature size data")
            for k, c in w["cities"].items():
                p = c["forecast_pct"]
                ticks = raw["cities"][k]["ticks"]
                action = (
                    keep(p["N"])
                    if early
                    else predict(
                        k,
                        p["N"],
                        p["I"],
                        c["others"],
                        ticks[:3] if init else ticks[1:],
                        history,
                    )
                )
                w["cities"][k] = {
                    **action,
                    "observed_pct": c["observed_pct"],
                    "observed_sign": c["observed_sign"],
                }
    common = joint(panels, price["groups"])
    panels["joint"] = common
    reports = {k: summary(ws) for k, ws in panels.items()}
    for k, report in reports.items():
        for period, row in report.items():
            row["aggregate_changes"] = row.pop("exit_count")
            if row["scores"]["N"] != parent[stage]["reports"][k][period]["scores"]["N"]:
                raise ValueError("changed reference scores")
        for period, rows in (
            ("all", panels[k]),
            ("census", panels[k][-55:]),
            ("prior", panels[k][:-55]),
        ):
            report.setdefault(period, {})["diagnostics"] = diagnostics(rows)
    result = {
        "reports": reports,
        "stability": {k: stability(common, k) for k in "BMAW"},
        "actions": [
            {"origin": w["origin"], "city": k, **c}
            for w in common
            for k, c in w["cities"].items()
            if "evidence" in c
        ],
    }
    checks = criteria(result)
    g = reports["joint"]["all"]
    checks["beats_resale"] = (
        g["pairs"]["B"]["net"] > g["diagnostics"]["contrasts"]["old"]["net"]
    )
    return {**result, "checks": checks, "passed": all(checks.values())}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**parent["code_sha256"], **parent["sources"]}.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    price = json.loads(_verified(OUTPUT_ROOT / PRICE, parent["inputs"][PRICE]))
    cal = calendar(
        parent["inputs"], json.loads(_verified(SOURCE, parent["inputs"][SOURCE.name]))
    )
    results = {s: study(parent, price, cal, s) for s in ("initial", "revision")}
    file = "scripts/analysis/run_city_paired_drag.py"
    return {
        **parent,
        "kind": "city_paired_drag_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        **results,
        "passed": all(x["passed"] for x in results.values())
        and all(acceptable(x, False) for x in parent["extra"].values()),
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
