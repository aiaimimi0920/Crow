"""Replay predeclared PMI reversal calls against the locked five-panel baseline."""

from __future__ import annotations

import argparse
import json
from collections import deque
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_decay_stability import DRAWS, SEED
from .city_direction import direction
from .city_direction_metrics import error, hit
from .city_five_panels import load_inputs
from .city_paired_study import summarize
from .city_pmi import SOURCE, SOURCE_SHA, authorize, load, pace, poll, predict
from .city_reversal_metrics import paired
from .run_city_contract_crossing import BASE
from .run_city_cycle_stress import join
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-credit-season-cross-20261213-v1.json"
PARENT_SHA = "f946290bc89ef8a40ddf9e7b7dd9afe1d33ebed7d8930dca23a3cf3496842746"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PMI_PROTOCOL_20261213.md"
PROTOCOL_SHA = "aa68d7667ccfc99924c897ac425f0946ad064a6b8788bbd5af78e4d92d0ea1c2"
ARMS = (
    "B",
    "G",
    "orders",
    "jobs",
    "broad",
    "build",
    "lag",
    "body",
    "strict",
    "original",
    "noMay",
    "noJan",
    "national",
    "local",
)
PAIRS = tuple(k + "-N" for k in ARMS) + ("B-local", "B-lag", "G-local", "G-lag", "G-B")


def settle(event: dict, cells: dict) -> dict:
    actions = []
    for city, panel in event["switched"].items():
        c = cells[event["origin"], city]
        actions.append(
            {
                "city": city,
                "panel": panel,
                "gain": int(hit(c, "B")) - int(hit(c, "N")),
                "error": error(c, "B") - error(c, "N"),
            }
        )
    return {**event, "actions": actions}


def replay(
    proxy: dict, calendars: dict, stage: str, surveys: dict
) -> tuple[dict, list]:
    groups = {
        name: {w["origin"]: w for w in p[stage]["windows"]} for name, p in proxy.items()
    }
    cells, trace, history = {}, [], []
    pending = deque()
    for t, w in groups["primary"].items():
        at = w["issued_on"]
        while pending and pending[0]["ready"] < at:
            history.append(settle(pending.popleft(), cells))
        survey = poll(surveys, t, at)
        vote = survey["votes"]["B"]
        event = {
            "origin": t,
            "vote": vote,
            "target": w["target_month"],
            "ready": w["label_ready"],
            "switched": {},
        }
        gates = {}
        for panel, windows in groups.items():
            if t not in windows:
                continue
            row = windows[t]
            if row["label_ready"] != event["ready"] or row["issued_on"] != at:
                raise ValueError("unmatched evidence dates")
            speeds = pace(calendars[panel], row, stage)
            gate = authorize(history, panel, vote, t, at)
            for k, c in row["cities"].items():
                n = c["forecast_pct"]["N"]
                p = predict(n, speeds[k], survey, gate["accept"])
                p.update(N=n, U=c["forecast_pct"]["U"])
                signs = {key: direction(v) for key, v in p.items()}
                cells[t, k] = {
                    "forecast_pct": p,
                    "forecast_sign": signs,
                    "observed_pct": c["observed_pct"],
                    "observed_sign": c["observed_sign"],
                }
                if signs["B"] != signs["N"]:
                    event["switched"][k] = panel
                    gates[panel] = gate
        if event["switched"]:
            pending.append(event)
        trace.append({**event, "issued_on": at, "survey": survey, "gates": gates})
    return cells, trace


def stress(rows: list, arm: str, full: dict) -> dict:
    pair = arm + "-N"
    net = full["pairs"][pair]["net"]
    years = sorted(
        ((net - r[pair], y) for y, r in full["omit_year"].items()), reverse=True
    )
    episodes = []
    last = -6
    for i, w in enumerate(rows):
        changed = [
            c
            for c in w["cities"].values()
            if c["forecast_sign"][arm] != c["forecast_sign"]["N"]
        ]
        if changed:
            if i - last >= 6:
                episodes.append({"net": 0, "months": {}})
            outcome = paired(changed, arm, "N")
            episodes[-1]["net"] += outcome["net"]
            episodes[-1]["months"][w["origin"]] = outcome
            last = i
    cuts = {
        "without2020": lambda t: t[:4] != "2020",
        "without2024": lambda t: t[:4] != "2024",
        "before": lambda t: t[:7] < "2023-08",
        "since": lambda t: t[:7] >= "2021-10",
    }
    return {
        "best_years": years[:2],
        "drop_two": net - sum(v for v, y in years[:2]),
        "episodes": episodes,
        "drop_best": net - max([0] + [e["net"] for e in episodes]),
        "periods": {
            k: paired(
                [c for w in rows if take(w["origin"]) for c in w["cities"].values()],
                arm,
                "N",
            )
            for k, take in cuts.items()
        },
    }


def decision(stats: dict, arm: str) -> dict:
    checks = {}
    for panel, periods in stats.items():
        for period in ("all", "recent"):
            g = periods[period]["scores"]
            x, n = g[arm], g["N"]
            checks[panel + "_" + period] = (
                x["hits"] > n["hits"]
                and x["mae_pp"] <= n["mae_pp"]
                and all(
                    x[k] >= n[k]
                    for k in ("directional_n", "balanced", "up_recall", "down_recall")
                )
            )
    joint = stats["joint"]["all"]
    risk = stats["joint"]["stress"][arm]
    checks["events"] = risk["drop_best"] > 0
    checks["years"] = risk["drop_two"] > 0
    checks["blocks"] = all(
        v[arm + "-N"]["hit_delta_pp"][0] > 0 for v in joint["intervals"].values()
    )
    for ref in ("local", "lag", "B") if arm == "G" else ("local", "lag"):
        checks["beat_" + ref] = joint["pairs"][arm + "-" + ref]["net"] > 0
    return checks


def study(proxy: dict, calendars: dict, stage: str, surveys: dict, prior: dict) -> dict:
    joint = join(proxy, stage)
    cells, trace = replay(proxy, calendars, stage, surveys)
    results = {}
    for key in ("primary", "external", "joint"):
        ws = joint if key == "joint" else proxy[key][stage]["windows"]
        rows = [
            {
                "origin": w["origin"],
                "cities": {k: cells[w["origin"], k] for k in w["cities"]},
            }
            for w in ws
        ]
        results[key] = {}
        for period, group in (("all", rows), ("recent", rows[-70:])):
            g = summarize(group, PAIRS)
            if g["scores"]["N"] != prior["results"][key][period]["scores"]["N"]:
                raise ValueError("unmatched N")
            results[key][period] = g
        if key == "joint":
            results[key]["stress"] = {
                a: stress(rows, a, results[key]["all"]) for a in "BG"
            }
    return {
        "results": results,
        "trace": trace,
        "checks": {a: decision(results, a) for a in "BG"},
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / file, h)
    for file, h in doc["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    proxy = json.loads(_verified(BASE, doc["inputs"][BASE.name]))["publication_proxy"]
    calendars = load_inputs()[2]
    surveys = load()
    results = {
        s: study(proxy, calendars, s, surveys, doc["publication_proxy"][s])
        for s in ("initial", "revision")
    }
    passed = {
        a: all(all(v["checks"][a].values()) for v in results.values()) for a in "BG"
    }
    code = doc["code_sha256"].copy()
    for name in ("city_pmi", "run_city_pmi"):
        path = f"scripts/analysis/{name}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    return {
        **doc,
        "kind": "city_pmi_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "sources": {**doc["sources"], SOURCE.relative_to(ROOT).as_posix(): SOURCE_SHA},
        "pmi_checked_on": "2026-12-13",
        "seed": SEED,
        "draws": DRAWS,
        "inputs": {**doc["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": code,
        "publication_proxy": results,
        "passed_by_arm": passed,
        "passed": any(passed.values()),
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
