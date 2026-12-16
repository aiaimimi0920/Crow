"""Check whether a proposed reversal is also emerging across local size bands."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_barometer_source import panel as northwest
from .city_breadth_source import BANDS
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_reversal_metrics import paired
from .city_size_fill import extend
from .city_timing_source import panel as coast
from .city_transfer import Panel, external
from .city_turn_gate import pace, score
from .run_city_calibration import INPUTS
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_path_match import checks
from .run_city_regime import _verified
from .run_city_size_fill import FILL
from .run_city_transfer import CUTOFF

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_RESISTANCE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "685456d7be919005fabf43257d51eb3f644f9180455ce38664ddbbeb12e45c48"
LEDGER = OUTPUT_ROOT / "city-scenario-shift-20261213-v1.json"
LEDGER_SHA = "ef646646ec2e8839e8ae6003692e9f124e6845592c277a23781a1d0d4effb9a6"


def support(cal: Calendar, city: str, m: date, at: date, side: int) -> dict | None:
    local = pace(cal, city, m, at)
    if local is None:
        return None
    latest = direction(cal[m][1][city] - 100)
    aligned = side * direction(local["recent_pct"]) > 0
    improving = side * local["change_sign"] > 0
    return {
        **local,
        "latest": latest,
        "aligned": aligned,
        "improving": improving,
        "supports": aligned or (improving and side * latest >= 0),
    }


def decide(panel: Panel, city: str, m: date, at: date, prior: dict) -> dict:
    prices, bands = panel
    pct = {k: prior[k] for k in "UFAQ"}
    q, proposal = pct["Q"], prior["B"]
    pct.update(dict.fromkeys("BSMN", q))
    pct["T"] = proposal
    evidence = None
    if proposal != q:
        if not direction(q) or proposal != -q / 2:
            raise ValueError("unexpected proposed reversal")
        side = -direction(q)
        votes = {b: support(bands[b], city, m, at, side) for b in BANDS}
        aggregate = support(prices, city, m, at, side)
        if aggregate and all(votes.values()):
            evidence = {"aggregate": aggregate, "bands": votes}
            if aggregate["supports"]:
                pct["S"] = proposal
            for k, field in (("B", "supports"), ("M", "aligned"), ("N", "improving")):
                if sum(v[field] for v in votes.values() if v) >= 2:
                    pct[k] = proposal
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
        "evidence": evidence,
    }


def project(panel: Panel, stage: str, w: dict) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    m = add_months(origin.replace(day=1), {"initial": -2, "revision": -1}[stage])
    public, cities = panel[0][m]
    if (
        str(m)[:7] != w["reference_month"]
        or public > at
        or (at != (origin if stage == "initial" else public))
        or w["cities"].keys() != cities.keys()
    ):
        raise ValueError("misaligned local inputs")
    calls = {
        k: decide(panel, k, m, at, c["forecast_pct"]) for k, c in w["cities"].items()
    }
    return {**{k: w[k] for k in (*DATES, "R")}, "cities": calls}


def diagnostics(rows: list[dict]) -> dict:
    groups: dict[str, list] = {
        k: []
        for k in (
            "allowed",
            "blocked",
            "missing",
            "up",
            "down",
            "follow",
            "counter",
            "outside_years",
        )
    }
    for w in rows:
        for c in w["cities"].values():
            s = c["forecast_sign"]
            if w["origin"][:4] not in {"2021", "2023"}:
                groups["outside_years"].append(c)
            if s["T"] == s["Q"]:
                continue
            if c["evidence"] is None:
                groups["missing"].append(c)
            if s["B"] == s["Q"]:
                groups["blocked"].append(c)
                continue
            groups["allowed"].append(c)
            groups["up" if s["B"] > 0 else "down"].append(c)
            groups["follow" if s["B"] == w["R"] else "counter"].append(c)
    return {
        k: paired(cs, "T" if k in {"missing", "blocked"} else "B", "Q")
        for k, cs in groups.items()
    }


def evaluate(panel: Panel, stage: str, prior: dict) -> dict:
    windows = prior["windows"]
    calls = [project(panel, stage, w) for w in windows]
    rows = [score(panel[0], c, w) for c, w in zip(calls, windows, strict=True)]
    result: dict = {"windows": rows}
    for key, group in (("all", rows), ("matched", rows[-156:]), ("recent", rows[-70:])):
        if key not in prior:
            continue
        stats = summarize(group, PAIRS)
        for k in "UFAQT":
            if stats["scores"][k] != prior[key]["scores"]["B" if k == "T" else k]:
                raise ValueError("changed reference scores")
        result[key] = {**stats, "diagnostics": diagnostics(group)}
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    code["scripts/analysis/run_city_resistance.py"] = sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    split = {k: INPUTS[k][0] for k in ("extra", "early", "recent")}
    split["fill"] = FILL
    wanted = {p.name for p in (*FILES.values(), *split.values())}
    docs = {}
    for name, digest in old["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)["sources"]
    primary = {k: docs[p.name] for k, p in split.items()}
    panels: dict[str, Panel] = {
        "primary": (
            price_calendar("primary", docs[FILES["primary"].name]),
            extend(primary, "publication_proxy"),
        ),
        "external": external(docs[FILES["external"].name], "publication_proxy", CUTOFF),
        "replication": northwest(docs[FILES["replication"].name], "publication_proxy"),
        "fresh": coast(docs[FILES["fresh"].name])[0],
    }
    first = min(old["first_retrieval"].values())
    proxy: dict[str, dict] = {}
    gates = {}
    for name, panel in panels.items():
        proxy[name] = {}
        for stage, group in old["publication_proxy"][name].items():
            if old["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= first for w in group["windows"]):
                raise ValueError("review actual clock")
            proxy[name][stage] = evaluate(panel, stage, group)
        gates[name] = checks(proxy[name])
        gates[name]["outside_years"] = (
            proxy[name]["initial"]["all"]["diagnostics"]["outside_years"]["net"] > 0
        )
    return {
        **old,
        "kind": "resale_resistance_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**old["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "numpy_version": np.__version__,
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in ("primary", "external")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    data = build()
    raw = (
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), data["passed"])


if __name__ == "__main__":
    main()
