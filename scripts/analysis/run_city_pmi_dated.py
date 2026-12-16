"""Recheck a locked local opposition rule against a second publication calendar."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import hit
from .city_paired_study import summarize
from .city_pmi import load, poll
from .city_pmi_dated import (
    PROTOCOL,
    PROTOCOL_SHA,
    SOURCE,
    SOURCE_SHA,
    dated,
    permutations,
)
from .city_pmi_local import project
from .run_city_contract_crossing import BASE
from .run_city_cycle_stress import join
from .run_city_pmi import stress
from .run_city_pmi_local import SOURCE as RESALE
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-pmi-local-20261213-v1.json"
PARENT_SHA = "a101376b73280a1b6120c14cd5618a1d3521d5ec9ce8f81c1d4af4dafe252670"
PAIRS = tuple(a + "-N" for a in ("D", "C", "H", "L", "M", "now", "prior")) + (
    "D-H",
    "now-prior",
)


def trace(proxy: dict, stage: str, data: dict) -> dict:
    out = {}
    for w in proxy["primary"][stage]["windows"]:
        t = w["origin"]
        info = poll(data, t, w["issued_on"])
        now = info["now"]
        out[t] = {
            "visible": bool(now and now["visible"]),
            "active": bool(info["votes"]["B"]),
            "public": now["public"] if now else None,
            "net": 0,
            "events": {},
        }
    return out


def revise(c: dict, info: dict, previous: dict | None, december: bool) -> dict:
    base = c["forecast_pct"]
    eligible = info["visible"] and c["forecast_sign"]["L"] != c["forecast_sign"]["N"]
    pair = eligible and previous and previous["visible"]
    arms = {
        "L": eligible,
        "D": eligible and info["active"],
        "M": eligible and december,
        "now": pair and info["active"],
        "prior": pair and previous["active"],
    }
    p = {a: base["L"] if ok else base["N"] for a, ok in arms.items()}
    p.update({a: base[a] for a in "UNCH"})
    return {
        **c,
        "forecast_pct": p,
        "forecast_sign": {k: direction(q) for k, q in p.items()},
    }


def study(
    proxy: dict, stage: str, old: dict, data: dict, cal: dict, prior: dict
) -> dict:
    joint = join(proxy, stage)
    cells, _ = project(proxy, stage, old, cal)
    months = trace(proxy, stage, data)
    for (t, k), c in cells.items():
        prev = months.get(str(add_months(date.fromisoformat(t), -12)))
        m = months[t]
        z = revise(c, m, prev, t[5:7] == "12")
        cells[t, k] = z
        if z["forecast_sign"]["N"] != z["forecast_sign"]["L"]:
            gain = int(hit(z, "L")) - int(hit(z, "N"))
            m["net"] += gain
            m["events"][k] = {"gain": gain, "direction": z["forecast_sign"]["N"]}
    stats = {}
    for name in ("primary", "external", "joint"):
        ws = joint if name == "joint" else proxy[name][stage]["windows"]
        rows = [
            {
                "origin": w["origin"],
                "cities": {k: cells[w["origin"], k] for k in w["cities"]},
            }
            for w in ws
        ]
        stats[name] = {}
        for period, group in (("all", rows), ("recent", rows[-70:])):
            g = summarize(group, PAIRS)
            if any(
                g["scores"][a] != prior["results"][name][period]["scores"][a]
                for a in "NCH"
            ):
                raise ValueError("unmatched old clock")
            stats[name][period] = g
        if name == "joint":
            stats[name]["stress"] = stress(rows, "D", stats[name]["all"])
    return {"results": stats, "months": months}


def adjacent(results: dict, proxy: dict) -> list:
    initial = results["initial"]["months"]
    calendars = {
        s: {w["origin"]: w["reference_month"] for w in proxy["primary"][s]["windows"]}
        for s in results
    }
    links = []
    for t, m in results["revision"]["months"].items():
        if not m["active"] or not m["events"]:
            continue
        next_day = str(add_months(date.fromisoformat(t), 1))
        if next_day not in initial:
            continue
        if calendars["revision"][t] != calendars["initial"][next_day]:
            raise ValueError("new price release in adjacent match")
        other = initial[next_day]
        for k, r in m["events"].items():
            peer = other["events"].get(k)
            links.append(
                {
                    "city": k,
                    "origin": t,
                    "next": next_day,
                    "revision": r,
                    "next_eligible": peer,
                    "next_signal": other["active"],
                    "next_visible": other["visible"],
                }
            )
    return links


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / file, h)
    for file, h in doc["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)

    def read(path):
        return json.loads(_verified(path, doc["inputs"][path.name]))

    proxy = read(BASE)["publication_proxy"]
    cal = {
        date.fromisoformat(r["observation_month"] + "-01"): r
        for r in read(RESALE)["sources"]
    }
    old, data = load(), dated()
    results = {
        s: study(proxy, s, old, data, cal, r)
        for s, r in doc["publication_proxy"].items()
    }
    code = doc["code_sha256"].copy()
    for file in (
        "scripts/analysis/city_pmi_dated.py",
        "scripts/analysis/run_city_pmi_dated.py",
    ):
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    return {
        **{k: v for k, v in doc.items() if k not in ("passed_by_arm", "passed")},
        "kind": "city_pmi_dated_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**doc["inputs"], PARENT.name: PARENT_SHA},
        "sources": {**doc["sources"], SOURCE.relative_to(ROOT).as_posix(): SOURCE_SHA},
        "code_sha256": code,
        "crosscheck_on": "2026-12-13",
        "publication_proxy": results,
        "adjacent": adjacent(results, proxy),
        "retrospective_only": permutations(
            {s: r["months"] for s, r in results.items()}
        ),
        "original_passed": doc["passed"],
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
