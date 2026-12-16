"""Calibrate mature six-month risk with published first-month outcomes."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .run_city_down_risk import evaluate_risk, metrics, stress, window
from .run_city_down_scale import CSV, joint
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-down-risk-20261213-v1.json"
PARENT_SHA = "5acb19d4c8f10a506408cd3a60f9260703e344b3b8c3cd951f6a6a917034202f"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_DOWN_PARTIAL_PROTOCOL_20261213.md"
PROTOCOL_SHA = "0a4f58f59958f1795e543bd24c854d40ca0450f316437076629cef393906a560"


def adjust(p: float, a: float, b: float) -> float:
    if a == b:
        return p
    up = p * b * (1 - a)
    return up / (up + (1 - p) * a * (1 - b))


def first(w: dict, release: dict, at: str, groups: dict) -> dict:
    t = date.fromisoformat(w["origin"])
    if (
        release["reference_month"] != str(add_months(t, 1))[:7]
        or release["origin"] != str(add_months(t, 2))
        or not w["issued_on"] < release["issued_on"] <= at
        or release["cities"].keys() != w["cities"].keys()
    ):
        raise ValueError("unavailable or misaligned first month")
    counts = {g: [0, 0] for g in sorted(set(groups.values()))}
    for k, c in w["cities"].items():
        if c["unanimous"]:
            counts[groups[k]][0] += int(release["cities"][k]["ticks"][-1] > 1000)
            counts[groups[k]][1] += 1
    return {"origin": w["origin"], "published": release["issued_on"], "counts": counts}


def support(batch: list[dict], exclude: str) -> list[int]:
    pairs = [v for r in batch for g, v in r["counts"].items() if g != exclude]
    return [sum(x) for x in zip(*pairs, strict=True)] if pairs else [0, 0]


def rates(slow: list[dict], fast: list[dict], delay: list[dict], group: str) -> dict:
    s, f, d = [support(batch, group) for batch in (slow, fast, delay)]
    a = (s[0] + 0.5) / (s[1] + 1)

    def recent(q: list[int]) -> float:
        return (q[0] + 52 * a) / (q[1] + 52) if q[1] else a

    return {
        "slow": s,
        "fast": f,
        "delay": d,
        "a": a,
        "b": recent(f),
        "lagged": recent(d),
    }


def issue(
    idx: int, ws: list[dict], prices: list[dict], old: dict, groups: dict
) -> dict:
    w = ws[idx]
    at = w["issued_on"]
    if (
        w["origin"] != old["origin"]
        or at != old["issued_on"]
        or prices[idx]["issued_on"] != at
    ):
        raise ValueError("changed forecast date")
    train = window(ws[:idx], at)
    if train[0]["origin"] != old["from"] or train[-1]["origin"] != old["to"]:
        raise ValueError("changed mature history")

    def point(j: int) -> dict:
        return first(ws[j], prices[j + 2], at, groups)

    start = next(j for j, r in enumerate(ws[:idx]) if r["origin"] == old["from"])
    slow = [point(j) for j in range(start, start + 36)]
    batch = [point(j) for j in range(idx - 8, idx - 1)]
    if not batch[-2]["published"] < at == batch[-1]["published"]:
        raise ValueError("late first month")
    fits = {
        g: rates(slow, batch[1:], batch[:-1], g) for g in sorted(set(groups.values()))
    }
    prob = {}
    for k, p in old["prob"].items():
        v = fits[groups[k]]
        prob[k] = {
            "B": adjust(p["B"], v["a"], v["b"]),
            "U": p["U"],
            "R": p["B"],
            "S": adjust(p["B"], v["a"], v["lagged"]),
            "F": v["b"],
        }
    return {
        "origin": w["origin"],
        "issued_on": at,
        "edition": w["edition"],
        "from": old["from"],
        "to": old["to"],
        "short": batch,
        "fits": fits,
        "prob": prob,
    }


def report(calls: list[dict], labels: dict, universe: set[str]) -> dict:
    result = evaluate_risk(calls, labels, universe)
    data = {
        c["origin"]: [
            (v, int(labels[c["origin"]][k]["observed_sign"] == 1))
            for k, v in c["prob"].items()
            if k in universe
        ]
        for c in calls
    }
    rows = [r for m in data.values() for r in m]
    result["scores"]["F"] = metrics(rows, "F")
    result["annual"] = {
        year: {
            q: metrics([r for d, m in data.items() if d.startswith(year) for r in m], q)
            for q in "BURSF"
        }
        for year in sorted({d[:4] for d in data})
    }
    return result


def gates(reports: dict, draws: int) -> dict:
    checks = {}
    for name, g in reports.items():
        a = g["census"]
        s = a["scores"]
        p = g["press"]["scores"]
        checks[name + "_bias"] = abs(s["B"]["bias"]) <= abs(s["R"]["bias"])
        checks[name + "_press"] = all(
            p["B"][m] <= p["R"][m] for m in ("brier", "log_loss")
        )
        checks[name + "_loss"] = all(
            s["B"][m] < s[k][m] for k in "UR" for m in ("brier", "log_loss")
        )
        checks[name + "_blocks"] = all(
            v["draws"] == draws and v["R"][1] < 0 for v in a["intervals"].values()
        )
        checks[name + "_years"] = all(
            v["B"]["brier"] < v["R"]["brier"] for v in a["omit_year"].values()
        )
        checks[name + "_sides"] = all(
            v["B"]["brier"] <= v["R"]["brier"] for v in a["sides"].values()
        )
    return checks


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _verified(CSV, parent["scale_csv_sha256"])

    def source(name: str) -> dict:
        return json.loads(_verified(OUTPUT_ROOT / name, parent["inputs"][name]))

    base = source("city-down-scale-20261213-v1.json")
    prices = source("city-revision-transfer-20261213-v1.json")
    groups = parent["groups"]
    panels = {k: p["windows"] for k, p in base["publication_proxy"].items()}
    common = joint(panels, groups)
    quotes = joint(
        {k: p["windows"] for k, p in prices["publication_proxy"].items()}, groups
    )
    ids = [i for i, w in enumerate(common) if w["edition"] != "unknown"]
    calls = [
        issue(i, common, quotes, c, groups)
        for i, c in zip(ids, parent["calls"], strict=True)
    ]
    labels = {w["origin"]: w["cities"] for w in common}
    reports = {
        name: {
            era: report(
                [c for c in calls if c["edition"] == era],
                labels,
                {k for k, g in groups.items() if name == "joint" or g == name},
            )
            for era in ("census", "press")
        }
        for name in ("joint", "primary", "external")
    }
    checks = gates(reports, parent["draws"])
    file = "scripts/analysis/run_city_down_partial.py"
    return {
        **{
            k: parent[k]
            for k in (
                "verified_forecast_accuracy",
                "historical_vintage_verified",
                "groups",
                "draws",
                "seed",
                "early_csv_sha256",
                "newhome_csv_sha256",
                "scale_csv_sha256",
                "sensitivity_only",
            )
        },
        "kind": "city_down_partial_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        "policy_keys": {"B": "P", "R": "previous_B", "U": "U", "S": "D", "F": "F"},
        "calls": calls,
        "risk": reports,
        "risk_checks": checks,
        "risk_passed": all(checks.values()),
        **stress(panels, base["extra"]["windows"], groups, calls),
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
