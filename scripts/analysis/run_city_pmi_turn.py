"""Test whether a national survey can flag premature changes in the forecast itself."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from statistics import median

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_paired_study import summarize
from .city_pmi import load, poll
from .city_reversal_metrics import paired
from .run_city_contract_crossing import BASE
from .run_city_cycle_stress import join
from .run_city_pmi import stress
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-pmi-20261213-v1.json"
PARENT_SHA = "396fff3d64ef7493d52167cdd52f248db799c341d7cb7c05b8ca9aec1eecab09"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PMI_TURN_PROTOCOL_20261213.md"
PROTOCOL_SHA = "ec0c77f98f6de441dd9fb2395dc0dc8d13abf742cf458b5ea73bddda7206504a"
ARMS = ("B", "H", "allturn", "level", "oppose", "lag", "strict")
CONTROLS = {"B": ("allturn", "lag"), "H": ("allturn", "lag", "level", "B")}
PAIRS = tuple(k + "-N" for k in ARMS) + tuple(
    k + "-" + v for k, refs in CONTROLS.items() for v in refs
)


def signal(data: dict, t: str, at: str) -> dict:
    info = poll(data, t, at)
    visible = bool(info["now"] and info["now"]["visible"])
    levels = []
    if visible:
        start = date.fromisoformat(t).replace(day=1)
        months = [data[add_months(start, -j)] for j in (1, 2, 3)]
        levels = [median(r["ticks"][i] for r in months) for i in (0, 4)]
    return {
        "visible": visible,
        "orders": levels,
        **{k: info["votes"][k] for k in ("B", "lag", "strict")},
    }


def policies(n: float, previous: list[int], info: dict) -> dict:
    s = direction(n)
    if not s or previous[-3:] != [-s] * 3:
        return dict.fromkeys(ARMS, n)
    low = info["visible"] and all(s * (level - 500) < 0 for level in info["orders"])
    same = info["B"] == s
    switch = {
        "B": same,
        "H": same and low,
        "allturn": info["visible"],
        "level": low,
        "oppose": info["B"] == -s,
        "lag": info["lag"] == s,
        "strict": info["strict"] == s,
    }
    return {k: -n / 2 if v else n for k, v in switch.items()}


def project(proxy: dict, stage: str, data: dict, prior: dict) -> dict:
    trace = {r["origin"]: r for r in prior["trace"]}
    cells = {}
    for panel, p in proxy.items():
        past = {}
        last = None
        for w in p[stage]["windows"]:
            t = w["origin"]
            if last and str(add_months(last, 1)) != t:
                raise ValueError("nonconsecutive forecast history")
            last = date.fromisoformat(t)
            info = signal(data, t, w["issued_on"])
            if info["B"] != trace[t]["vote"] or w["issued_on"] != trace[t]["issued_on"]:
                raise ValueError("survey clock drift")
            for k, c in w["cities"].items():
                n = c["forecast_pct"]["N"]
                history = past.setdefault(k, [])
                q = policies(n, history, info)
                q.update(N=n, U=c["forecast_pct"]["U"])
                history.append(direction(n))
                cells[t, k] = {
                    "panel": panel,
                    "signal": info,
                    "forecast_pct": q,
                    "forecast_sign": {a: direction(v) for a, v in q.items()},
                    "observed_sign": c["observed_sign"],
                    "observed_pct": c["observed_pct"],
                }
    return cells


def events(rows: list) -> dict:
    groups = {"same": [], "opposite": [], "neutral": []}
    months = {}
    for w in rows:
        turn = {
            k: c
            for k, c in w["cities"].items()
            if c["forecast_sign"]["N"] != c["forecast_sign"]["allturn"]
        }
        if not turn:
            continue
        records = {}
        strata = {}
        for k, c in turn.items():
            s = c["forecast_sign"]
            key = (
                "same"
                if s["B"] != s["N"]
                else "opposite"
                if s["oppose"] != s["N"]
                else "neutral"
            )
            groups[key].append(c)
            strata.setdefault(s["N"], set()).add(key)
            records[k] = {
                "panel": c["panel"],
                "direction": s["N"],
                "class": key,
                "truth": c["observed_sign"],
                "H": s["H"] != s["N"],
            }
        months[w["origin"]] = {
            "signal": next(iter(turn.values()))["signal"],
            "actions": records,
            "matched": sum(len(v) > 1 for v in strata.values()),
            "same": paired(
                [c for k, c in turn.items() if records[k]["class"] == "same"],
                "allturn",
                "N",
            ),
            "others": paired(
                [c for k, c in turn.items() if records[k]["class"] != "same"],
                "allturn",
                "N",
            ),
        }
    return {
        "by_class": {k: paired(v, "allturn", "N") for k, v in groups.items()},
        "months": months,
        "matched": sum(m["matched"] for m in months.values()),
        "same_month_peers": {
            k: sum(m["others"][k] for m in months.values() if m["same"]["n"])
            for k in ("n", "gained", "lost", "net")
        },
        "oracle_month_bound": sum(max(0, m["same"]["net"]) for m in months.values()),
    }


def decision(stats: dict, arm: str) -> dict:
    checks = {}
    for key, g in stats.items():
        for period in ("all", "recent"):
            scores = g[period]["scores"]
            x, n = scores[arm], scores["N"]
            checks[key + "_" + period] = (
                x["hits"] > n["hits"]
                and x["mae_pp"] <= n["mae_pp"]
                and all(
                    x[k] >= n[k]
                    for k in ("up_recall", "down_recall", "balanced", "directional_n")
                )
            )
    joint = stats["joint"]
    checks["blocks"] = all(
        v[arm + "-N"]["hit_delta_pp"][0] > 0 for v in joint["all"]["intervals"].values()
    )
    for k in ("drop_two", "drop_best"):
        checks[k] = joint["stress"][arm][k] > 0
    for v in CONTROLS[arm]:
        checks["beat_" + v] = joint["all"]["pairs"][arm + "-" + v]["net"] > 0
    return checks


def study(proxy: dict, stage: str, data: dict, prior: dict) -> dict:
    joint = join(proxy, stage)
    cells = project(proxy, stage, data, prior)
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
        results[key] = {"events": events(rows)}
        for period, group in (("all", rows), ("recent", rows[-70:])):
            g = summarize(group, PAIRS)
            if g["scores"]["N"] != prior["results"][key][period]["scores"]["N"]:
                raise ValueError("unmatched N")
            results[key][period] = g
        if key == "joint":
            results[key]["stress"] = {
                a: stress(rows, a, results[key]["all"]) for a in CONTROLS
            }
    return {"results": results, "checks": {a: decision(results, a) for a in CONTROLS}}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / file, h)
    for file, h in doc["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    proxy = json.loads(_verified(BASE, doc["inputs"][BASE.name]))["publication_proxy"]
    data = load()
    results = {
        s: study(proxy, s, data, doc["publication_proxy"][s])
        for s in ("initial", "revision")
    }
    passed = {
        a: all(all(v["checks"][a].values()) for v in results.values()) for a in CONTROLS
    }
    path = "scripts/analysis/run_city_pmi_turn.py"
    return {
        **doc,
        "kind": "city_pmi_turn_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**doc["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **doc["code_sha256"],
            path: sha256((ROOT / path).read_bytes()).hexdigest(),
        },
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
