"""Audit premature-turn warnings by survey clock, calendar and label precision."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import date
from hashlib import sha256
from math import prod
from random import Random

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_five_panels import load_inputs
from .city_paired_study import summarize
from .city_pmi import consensus, load, window
from .city_reversal_metrics import paired
from .run_city_contract_crossing import BASE
from .run_city_cycle_stress import join
from .run_city_pmi import stress
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-pmi-turn-20261213-v1.json"
PARENT_SHA = "30f408e597cc5a0c20df1ad7b53592af533dd0524390a1e615e12139926f34f4"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PMI_CLOCK_PROTOCOL_20261213.md"
PROTOCOL_SHA = "cea36bd90df995b7748938fbb9b8f14f2f2af856ec6feed2592db64b0a8c2053"
ARMS = "COB"
PAIRS = tuple(a + "-N" for a in ARMS)
DRAWS = 4000
SEED = 20261213


def clocks(data: dict, t: str, at: str) -> dict:
    first = date.fromisoformat(t).replace(day=1)
    votes = []
    for lag in range(1, 14):
        info = window(data, first, date.fromisoformat(at), lag)
        v = (
            consensus([info["delta"][i] for i in (0, 1, 4, 5)])
            if info and info["visible"]
            else None
        )
        votes.append(v)
        if lag == 1:
            strict = v if info and info["strict_visible"] else None
    return {"votes": votes, "strict": strict}


def bounds(t: str, calendar: dict, k: str) -> dict:
    start = date.fromisoformat(t).replace(day=1)
    ticks = [round(calendar[add_months(start, i)][1][k] * 10) for i in range(1, 7)]
    scale = 2000**6
    lo, hi = [prod(2 * x + d for x in ticks) - scale for d in (-1, 1)]
    return {
        "lower": 100 * lo / scale,
        "upper": 100 * hi / scale,
        "stable": lo > 0 or hi < 0,
    }


def fires(arm: str, v: int | None, s: int) -> bool:
    if not v:
        return False
    return {"C": True, "O": s == -v, "B": s == v}[arm]


def outcome(c: dict, action: dict | None, v: int | None) -> dict:
    n = c["forecast_pct"]["N"]
    p = {a: -n / 2 if action and fires(a, v, direction(n)) else n for a in ARMS}
    p.update(N=n, U=c["forecast_pct"]["U"])
    return {
        "forecast_pct": p,
        "forecast_sign": {k: direction(q) for k, q in p.items()},
        "observed_pct": c["observed_pct"],
        "observed_sign": c["observed_sign"],
    }


def count(actions: list, arm: str, v: int | None) -> tuple:
    chosen = [a for a in actions if fires(arm, v, a["direction"])]
    return len(chosen), sum(
        int(-a["direction"] == a["truth"]) - int(a["direction"] == a["truth"])
        for a in chosen
    )


def delays(series: dict, arm: str) -> dict:
    def run(items):
        changed, net = 0, 0
        for actions, v in items:
            n, gain = count(actions, arm, v)
            changed += n
            net += gain
        return {"changed": changed, "net": net}

    complete = [m for m in series.values() if None not in m["votes"]]
    return {
        "months": len(complete),
        "strict": run((m["actions"], m["strict"]) for m in series.values()),
        "delays": [
            run((m["actions"], m["votes"][j]) for m in complete) for j in range(13)
        ],
    }


def shuffle(stages: dict, draws: int = DRAWS) -> dict:
    by_year = defaultdict(list)
    for t, m in stages["initial"].items():
        v = m["votes"][0]
        other = stages["revision"][t]["votes"][0]
        if v is not None and other is not None:
            if v != other:
                raise ValueError("unmatched survey vintage")
            by_year[t[:4]].append(t)
    rng = Random(SEED)
    groups = list(by_year.values())
    offsets = [[rng.randrange(len(ts)) for ts in groups] for _ in range(draws)]
    result = {}
    for arm in ARMS:
        observed, dist = {}, {}
        for stage, series in stages.items():
            grids = []
            for ts in groups:
                grids.append(
                    [
                        sum(
                            count(
                                series[t]["actions"],
                                arm,
                                series[ts[(i + j) % len(ts)]]["votes"][0],
                            )[1]
                            for i, t in enumerate(ts)
                        )
                        for j in range(len(ts))
                    ]
                )
            observed[stage] = sum(grid[0] for grid in grids)
            dist[stage] = [
                sum(g[j] for g, j in zip(grids, idx, strict=True)) for idx in offsets
            ]
        exceed = {
            s: sum(v >= observed[s] for v in values) for s, values in dist.items()
        }
        exceed["both"] = sum(
            all(dist[s][i] >= observed[s] for s in stages) for i in range(draws)
        )
        result[arm] = {
            "net": observed,
            "at_least": exceed,
            "share": {k: v / draws for k, v in exceed.items()},
        }
    return {
        "visible": sum(map(len, groups)),
        "draws": draws,
        "seed": SEED,
        "arms": result,
    }


def checks(stats: dict, arm: str) -> dict:
    result = {}
    for name, p in stats.items():
        for period in ("all", "recent"):
            g = p[period]["scores"]
            x, n = g[arm], g["N"]
            result[name + "_" + period] = (
                x["hits"] > n["hits"]
                and x["mae_pp"] <= n["mae_pp"]
                and all(
                    x[k] >= n[k] for k in ("up_recall", "down_recall", "directional_n")
                )
            )
    joint = stats["joint"]
    result["blocks"] = all(
        z[arm + "-N"]["hit_delta_pp"][0] > 0 for z in joint["all"]["intervals"].values()
    )
    for k in ("drop_two", "drop_best"):
        result[k] = joint["stress"][arm][k] > 0
    d = joint["clocks"][arm]
    result["strict"] = d["strict"]["net"] > 0
    result["early"] = d["delays"][0]["net"] > max(z["net"] for z in d["delays"][1:])
    return result


def study(proxy: dict, stage: str, data: dict, cal: dict, prior: dict) -> dict:
    joint = join(proxy, stage)
    events = prior["results"]["joint"]["events"]["months"]
    days = {w["origin"]: w["issued_on"] for w in proxy["primary"][stage]["windows"]}
    series = {}
    changes = []
    rows = {}
    for w in joint:
        t = w["origin"]
        info = clocks(data, t, days[t])
        v = info["votes"][0]
        actions = events[t]["actions"] if t in events else {}
        series[t] = {**info, "actions": list(actions.values())}
        rows[t] = {}
        for k, c in w["cities"].items():
            a = actions.get(k)
            rows[t][k] = outcome(c, a, v)
            if a:
                if (
                    v is None
                    or a["truth"] != c["observed_sign"]
                    or a["direction"] != direction(c["forecast_pct"]["N"])
                    or v != events[t]["signal"]["B"]
                ):
                    raise ValueError("turn mismatch")
                if v:
                    changes.append(
                        {
                            "origin": t,
                            "city": k,
                            **a,
                            **bounds(t, cal[a["panel"]], k),
                            "strict": info["strict"] is not None,
                        }
                    )
    stats = {}
    for name in ("primary", "external", "joint"):
        ws = joint if name == "joint" else proxy[name][stage]["windows"]
        scored = []
        for w in ws:
            t = w["origin"]
            cs = (
                rows[t]
                if t in rows
                else {k: outcome(c, None, None) for k, c in w["cities"].items()}
            )
            scored.append({"origin": t, "cities": {k: cs[k] for k in w["cities"]}})
        stats[name] = {}
        for period, group in (("all", scored), ("recent", scored[-70:])):
            g = summarize(group, PAIRS)
            old = prior["results"][name][period]["scores"]
            if any(
                g["scores"][k] != old[ref]
                for k, ref in (("N", "N"), ("B", "B"), ("O", "oppose"))
            ):
                raise ValueError("baseline changed")
            stats[name][period] = g
        if name == "joint":
            stats[name]["stress"] = {
                a: stress(scored, a, stats[name]["all"]) for a in ARMS
            }
            stats[name]["clocks"] = {a: delays(series, a) for a in ARMS}
    extra = {
        name: paired(
            [rows[r["origin"]][r["city"]] for r in changes if r["panel"] == name],
            "C",
            "N",
        )
        for name in proxy
    }
    return {
        "results": stats,
        "changes": changes,
        "changed_by_panel": extra,
        "series": series,
        "checks": {a: checks(stats, a) for a in ARMS},
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / file, h)
    for file, h in doc["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    proxy = json.loads(_verified(BASE, doc["inputs"][BASE.name]))["publication_proxy"]
    data = load()
    calendars = load_inputs()[2]
    results = {
        s: study(proxy, s, data, calendars, doc["publication_proxy"][s])
        for s in ("initial", "revision")
    }
    passed = {
        a: all(all(v["checks"][a].values()) for v in results.values()) for a in ARMS
    }
    path = "scripts/analysis/run_city_pmi_clock.py"
    return {
        **doc,
        "kind": "city_pmi_clock_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**doc["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **doc["code_sha256"],
            path: sha256((ROOT / path).read_bytes()).hexdigest(),
        },
        "publication_proxy": results,
        "passed_by_arm": passed,
        "passed": any(passed.values()),
        "retrospective_shuffle": shuffle({s: r["series"] for s, r in results.items()}),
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
