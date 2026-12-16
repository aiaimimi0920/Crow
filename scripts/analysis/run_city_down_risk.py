"""Forward-only rebound probabilities from other city panels."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from math import log, log1p

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_size_stability import sample
from .run_city_down_alert import pressure
from .run_city_down_scale import CSV, evaluate, joint
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-down-alert-20261213-v1.json"
PARENT_SHA = "9f3cec4bbf9652fd0b1cf3a3b4ad312e506c509044cf7cb1a6e29a68cd900f55"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_DOWN_RISK_PROTOCOL_20261213.md"
PROTOCOL_SHA = "3d0a5df3f3f06181bf9bd90ba3e38eb1614fd45608e62f4be475c315a1bc0ba7"
MODES = "BURS"


def broad(w: dict) -> bool:
    if len(w["cities"]) != 52:
        raise ValueError("incomplete breadth")
    return sum(c["unanimous"] for c in w["cities"].values()) > 26


def window(past: list[dict], at: str) -> list[dict]:
    ready = [w for w in past if w["label_ready"] < at]
    if len(ready) < 36 or ready != past[: len(ready)]:
        raise ValueError("incomplete or unordered training clock")
    return ready[-36:]


def fit(train: list[dict], groups: dict, excluded: str, regime: bool) -> dict:
    counts = {k: [0, 0] for k in ("U", "R", "S0", "S1", "S2", "B0", "B1", "B2")}
    for w in train:
        matches = broad(w) == regime
        for k, c in w["cities"].items():
            if groups[k] == excluded or not c["unanimous"]:
                continue
            keys = ["U"]
            if matches:
                keys.append("R")
            if c["tier"] >= 0:
                keys.append("S" + str(c["tier"]))
                if matches:
                    keys.append("B" + str(c["tier"]))
            for key in keys:
                counts[key][0] += int(c["observed_sign"] == 1)
                counts[key][1] += 1
    return counts


def estimate(counts: dict, tier: int) -> dict:
    if tier not in (0, 1, 2):
        raise ValueError("unpublished tier")

    def shrink(key: str, prior: float, n: int) -> float:
        up, total = counts[key]
        return (up + prior * n) / (total + n) if total else prior

    u = shrink("U", 0.5, 1)
    r = shrink("R", u, 52)
    return {
        "U": u,
        "R": r,
        "B": shrink("B" + str(tier), r, 12),
        "S": shrink("S" + str(tier), u, 12),
    }


def issue(w: dict, past: list[dict], groups: dict) -> dict:
    at = w["issued_on"]
    train = window(past, at)
    regime = broad(w)
    fits = {g: fit(train, groups, g, regime) for g in sorted(set(groups.values()))}
    return {
        "origin": w["origin"],
        "issued_on": at,
        "edition": w["edition"],
        "broad": regime,
        "from": train[0]["origin"],
        "to": train[-1]["origin"],
        "last_ready": train[-1]["label_ready"],
        "fits": fits,
        "prob": {
            k: estimate(fits[groups[k]], c["tier"])
            for k, c in w["cities"].items()
            if c["unanimous"]
        },
    }


def metrics(rows: list[tuple[dict, int]], key: str) -> dict:
    n = len(rows)
    if not n:
        return {"n": 0}
    p = [(x[key], y) for x, y in rows]
    up = sum(y for _, y in p)
    avg = sum(v for v, _ in p) / n
    return {
        "n": n,
        "up": up,
        "mean": avg,
        "bias": avg - up / n,
        "brier": sum((v - y) ** 2 for v, y in p) / n,
        "log_loss": -sum(log(v) if y else log1p(-v) for v, y in p) / n,
        "over_half": sum(v > 0.5 for v, _ in p),
    }


def intervals(days: list[str], months: list[list[tuple[dict, int]]]) -> dict:
    n = np.array([len(row) for row in months])
    out: dict = {}
    for length in (12, 24):
        ix = sample(days, length)
        size = n[ix].sum(1)
        valid = size > 0
        out[length] = {"draws": int(valid.sum())}
        for key in "URS":
            delta = np.array(
                [
                    sum((x["B"] - y) ** 2 - (x[key] - y) ** 2 for x, y in row)
                    for row in months
                ]
            )
            values = delta[ix].sum(1)[valid] / size[valid]
            out[length][key] = (
                np.quantile(values, [0.025, 0.975]).tolist() if len(values) else None
            )
    return out


def evaluate_risk(calls: list[dict], labels: dict, universe: set[str]) -> dict:
    days = [call["origin"] for call in calls]
    months = [
        [
            (v, int(labels[c["origin"]][k]["observed_sign"] == 1))
            for k, v in c["prob"].items()
            if k in universe
        ]
        for c in calls
    ]
    rows = [r for m in months for r in m]
    summary = {k: metrics(rows, k) for k in MODES}
    sides = {
        str(y): {k: metrics([r for r in rows if r[1] == y], k) for k in MODES}
        for y in (0, 1)
    }
    years = {}
    for year in sorted({d[:4] for d in days}):
        rest = [
            r
            for d, m in zip(days, months, strict=True)
            if not d.startswith(year)
            for r in m
        ]
        years[year] = {k: metrics(rest, k) for k in MODES}
    return {
        "scores": summary,
        "sides": sides,
        "zero_brier": summary["B"]["up"] / len(rows) if rows else None,
        "intervals": intervals(days, months),
        "omit_year": years,
    }


def gates(reports: dict, draws: int) -> dict:
    checks = {}
    for group, g in reports.items():
        a = g["census"]
        s = a["scores"]
        p = g["press"]["scores"]
        checks[group + "_bias"] = abs(s["B"]["bias"]) <= abs(s["R"]["bias"])
        checks[group + "_press"] = all(
            p["B"][m] <= p["R"][m] for m in ("brier", "log_loss")
        )
        for k in "URS":
            checks[group + "_loss_" + k] = all(
                s["B"][m] < s[k][m] for m in ("brier", "log_loss")
            )
            checks[group + "_blocks_" + k] = all(
                v["draws"] == draws and v[k][1] < 0 for v in a["intervals"].values()
            )
            checks[group + "_years_" + k] = all(
                v["B"]["brier"] < v[k]["brier"] for v in a["omit_year"].values()
            )
    return checks


def stress(panels: dict, extra: list[dict], groups: dict, calls: list[dict]) -> dict:
    queues = {
        c["origin"]: {
            "selected": {
                slot: [k for k, p in c["prob"].items() if p[key] > 0.5]
                for slot, key in zip("BMSN", MODES, strict=True)
            }
        }
        for c in calls
    }
    raw = {
        name: [pressure(w, queues.get(w["origin"])) for w in ws]
        for name, ws in panels.items()
    }
    result = evaluate(raw, [pressure(w, None) for w in extra], joint(raw, groups))
    for section in (result["joint"], *result["publication_proxy"].values()):
        section.pop("stack")
    for section in (*result["publication_proxy"].values(), result["extra"]):
        section.pop("windows")
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _verified(CSV, parent["scale_csv_sha256"])
    panels = {k: p["windows"] for k, p in parent["publication_proxy"].items()}
    groups = parent["groups"]
    common = joint(panels, groups)
    calls = [
        issue(w, common[:idx], groups)
        for idx, w in enumerate(common)
        if w["edition"] != "unknown"
    ]
    labels = {w["origin"]: w["cities"] for w in common}
    reports = {
        name: {
            era: evaluate_risk(
                [c for c in calls if c["edition"] == era],
                labels,
                {k for k, g in groups.items() if name == "joint" or g == name},
            )
            for era in ("census", "press")
        }
        for name in ("joint", "primary", "external")
    }
    checks = gates(reports, parent["draws"])
    file = "scripts/analysis/run_city_down_risk.py"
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
        "kind": "city_down_risk_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        "calls": calls,
        "risk": reports,
        "risk_checks": checks,
        "risk_passed": all(checks.values()),
        **stress(panels, parent["extra"]["windows"], groups, calls),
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
