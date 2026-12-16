"""Common paired evaluation for selective vetoes of two frozen reversal signals."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_five_panels import PRIMARY, load_inputs
from .city_paired_study import summarize
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_dual_trigger import separate
from .run_city_path_match import checks
from .run_city_pulse import OMIT
from .run_city_range import diagnostics
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-dual-trigger-20261213-v1.json"
PARENT_SHA = "22912ea61290c96f2dabc73d14acfc0ec6fab6cfbda88d11ef1e0395f00293fc"
REFERENCE = {"T": "B", "S": "S", "L": "T"}
PAIRS = tuple("B-" + k for k in "UFAQTSLMNX") + tuple(k + "-Q" for k in "TSLMNX")
Project = Callable[[Calendar, Calendar, dict], dict]


def veto(c: dict, flags: dict[str, bool]) -> dict:
    old = c["forecast_pct"]
    q = old["Q"]
    active = c["active"]
    if active != "".join(k for k in "TS" if old[k] != q) or old["B"] != (
        -q / 2 if active else q
    ):
        raise ValueError("invalid joint amendment")
    pct = {k: old[k] for k in "UFAQ"}
    pct.update({k: old[v] for k, v in REFERENCE.items()})
    pct.update({k: q if flags[k] else old["B"] for k in "BMNX"})
    return {
        "source": active,
        "active": active if pct["B"] != q else "",
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def audit(rows: list[dict]) -> dict:
    diag = diagnostics(rows)
    diag["veto"] = diag.pop("protected")
    for key in ("outside_three", "without_beijing"):
        cs = [
            c
            for w in rows
            for city, c in w["cities"].items()
            if (
                w["origin"][:4] not in OMIT
                if key == "outside_three"
                else city != "北京"
            )
        ]
        diag[key] = paired(cs, "B", "Q")
    diag["withdrawn"] = {
        source: {
            k: paired(
                [
                    c
                    for w in rows
                    for c in w["cities"].values()
                    if c["source"] == source
                    and c["forecast_sign"][k] != c["forecast_sign"]["T"]
                ],
                k,
                "T",
            )
            for k in "BMNX"
        }
        for source in ("T", "S", "TS")
    }
    return diag


def evaluate(cal: Calendar, ref: Calendar, prior: dict, project: Project) -> dict:
    windows = prior["windows"]
    calls = [
        {**{k: w[k] for k in DATES}, "cities": project(cal, ref, w)} for w in windows
    ]
    rows = [score(cal, c, w) for c, w in zip(calls, windows, strict=True)]
    out: dict = {"windows": rows, "diagnostics": audit(rows)}
    for key, group in (("all", rows), ("recent", rows[-70:]), ("matched", rows[-156:])):
        if key not in prior:
            continue
        stats = summarize(group, PAIRS)
        if any(
            stats["scores"][k] != prior[key]["scores"][REFERENCE.get(k, k)]
            for k in "UFAQTSL"
        ):
            raise ValueError("changed reference scores")
        out[key] = {**stats, **separate(group)}
    return out


def gates(panel: dict) -> dict:
    d = panel["initial"]["diagnostics"]
    g = panel["initial"]["all"]
    return {
        **checks(panel),
        **{
            k: d[k]["net"] > 0
            for k in ("outside_years", "outside_three", "without_beijing")
        },
        **{"control_" + k: g["pairs"]["B-" + k]["net"] >= 0 for k in "LX"},
        "turns": d["turn_up"]["net"] + d["turn_down"]["net"] > 0,
        "up_2014": d["up_2014"]["net"] >= 0,
        "phases": all(p["net"] >= 0 for p in g["phases"]),
        "omit_episode": bool(g["episodes"])
        and all(p["omit_net"] > 0 for p in g["episodes"]),
        "omit_2023": all(g["omit_year"]["2023"][k] > 0 for k in ("B-Q", "B-T")),
    }


def common(proxy: dict, stage: str) -> dict:
    rows = [w for p in proxy.values() for w in p[stage]["windows"][-156:]]
    return {
        key: {
            k: paired(
                [
                    c
                    for w in rows
                    if key == "all" or w["origin"][:4] != "2023"
                    for c in w["cities"].values()
                ],
                "B",
                k,
            )
            for k in "QTS"
        }
        for key in ("all", "omit_2023")
    }


def build(name: str, protocol_sha: str, project: Project) -> dict:
    protocol = (
        ROOT / f"docs/analysis/six-month/CITY_{name.upper()}_PROTOCOL_20261213.md"
    )
    _verified(protocol, protocol_sha)
    old = json.loads(_verified(PARENT, PARENT_SHA))
    meta, ref, prices, _, _ = load_inputs()
    code = old["code_sha256"].copy()
    for path, digest in code.items():
        _verified(ROOT / path, digest)
    for path, digest in old["inputs"].items():
        _verified(OUTPUT_ROOT / path, digest)
    if old["retrieval"] != meta["retrieval"] or tuple(old["basket"]) != meta["basket"]:
        raise ValueError("changed availability or reference basket")
    for path in (Path(__file__), ROOT / f"scripts/analysis/run_city_{name}.py"):
        code[path.resolve().relative_to(ROOT.resolve()).as_posix()] = sha256(
            path.read_bytes()
        ).hexdigest()
    proxy = {
        k: {s: evaluate(prices[k], ref, p, project) for s, p in stages.items()}
        for k, stages in old["publication_proxy"].items()
    }
    report = {k: gates(p) for k, p in proxy.items()}
    combined = {s: common(proxy, s) for s in ("initial", "revision")}
    return {
        **old,
        "kind": f"resale_{name}_v1",
        "protocol_sha256": protocol_sha,
        "inputs": {**old["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": code,
        "publication_proxy": proxy,
        "checks": report,
        "common": combined,
        "passed": all(all(report[k].values()) for k in PRIMARY)
        and combined["initial"]["omit_2023"]["Q"]["net"] > 0,
    }


def main(name: str, protocol_sha: str, project: Project) -> None:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    raw = (
        json.dumps(
            build(name, protocol_sha, project),
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
        + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())
