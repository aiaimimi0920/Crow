"""Test turnover intensity and price acceleration on three locked calendars."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction_metrics import scores
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .city_volume_absorption import editions, project
from .city_weekly_turnover import CITIES, calendar
from .run_city_regime import _verified
from .run_city_turnover_lead import summary
from .run_city_weekly_turnover import DOCS, SOURCE, SOURCE_SHA, checks, focus

PROTOCOL = DOCS / "CITY_VOLUME_ABSORPTION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "91f88af83a806ea9548f4a92baca8cd89e6ec78254a069d975945846a4d7f32e"
EXTRA = DOCS / "CITY_VOLUME_ABSORPTION_SOURCES_20261213.csv"
EXTRA_SHA = "622a257f268dea64c8329da4d03008b640105fe9fd72b7cff99d378f5e3d1b3a"
PRIOR = OUTPUT_ROOT / "city-turnover-lead-20261213-v1.json"
PRIOR_SHA = "5c5fb74ea97c58f56074d889892e2bf840f810c26d8bd04d8b61cdc58f9ba529"


def replace_report(w: dict, reports: dict) -> dict:
    r = reports.get(w["origin"][:7])
    if r and r["public"] >= w["origin"]:
        raise ValueError("weekly report not available for initial forecast")
    return {
        **w,
        "report": r["code"] if r else None,
        "cities": {
            k: {**c, "volume": r["cities"].get(k) if r else None}
            for k, c in w["cities"].items()
        },
    }


def replay(prices: dict, old: dict, reports: dict, main: bool = False) -> dict:
    proxy: dict = {}
    for name, stages in old.items():
        proxy[name] = {}
        for stage, b in stages.items():
            ws = [replace_report(w, reports) for w in b["windows"]]
            calls = [
                project(
                    prices[name],
                    w,
                    ws[i - 1] if i and w["origin"] != "2022-01-12" else None,
                )
                for i, w in enumerate(ws)
            ]
            rows = [
                score(prices[name], call, w) for call, w in zip(calls, ws, strict=True)
            ]
            result: dict = {"windows": rows}
            if main:
                for row, prior in zip(rows, b["windows"], strict=True):
                    if row["origin"] != prior["origin"] or any(
                        c["forecast_pct"]["Z"]
                        != prior["cities"][city]["forecast_pct"]["B"]
                        for city, c in row["cities"].items()
                    ):
                        raise ValueError("changed lead forecast")
                for period, group in (("all", rows), ("recent", rows[-70:])):
                    g = summary(group)
                    if any(
                        g["scores"][k] != b[period]["scores"]["B" if k == "Z" else k]
                        for k in "UQTDZ"
                    ):
                        raise ValueError("changed forecast baseline")
                    result[period] = g
            proxy[name][stage] = result
    return proxy


def earlier(proxy: dict, stage: str) -> dict:
    rows = []
    for group in zip(
        *(p[stage]["windows"][-156:] for p in proxy.values()), strict=True
    ):
        w = group[0]
        if w["origin"][:4] != "2021":
            continue
        cells = {k: c for x in group for k, c in x["cities"].items() if k in CITIES}
        if cells.keys() != set(CITIES) or any(
            x["issued_on"] != w["issued_on"] for x in group
        ):
            raise ValueError("unaligned early panel")
        rows.append({**w, "cities": cells})
    cs = [c for row in rows for c in row["cities"].values()]
    if len(cs) != 72:
        raise ValueError("wrong early calendar")
    return {
        "windows": rows,
        "available": sum(c["volume"] is not None for c in cs),
        "both": sum(
            c["volume"] is not None and c["previous_week"] is not None for c in cs
        ),
        "scores": {k: scores(cs, k) for k in "DBZ"},
        "pairs": {k + "-D": paired(cs, k, "D") for k in "BZ"},
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    raw = _verified(SOURCE, SOURCE_SHA)
    first, early = editions(raw, _verified(EXTRA, EXTRA_SHA))
    old = json.loads(_verified(PRIOR, PRIOR_SHA))
    for k, h in old["code_sha256"].items():
        _verified(ROOT / k, h)
    for k, h in old["inputs"].items():
        _verified(OUTPUT_ROOT / k, h)
    meta, _, prices, _, _ = load_inputs()
    if old["source_sha256"] != SOURCE_SHA or old["retrieval"] != meta["retrieval"]:
        raise ValueError("changed sources")
    history = old["publication_proxy"]
    proxy = replay(prices, history, calendar(raw), True)
    check = replay(prices, history, {**first, **early})
    six: dict = {}
    local: dict = {}
    alternate: dict = {}
    past: dict = {}
    for stage in ("initial", "revision"):
        rows = focus(proxy, stage)
        six[stage] = summary(rows)
        local[stage] = summary(
            [{**w, "cities": {"扬州": w["cities"]["扬州"]}} for w in rows]
        )
        ws = focus(check, stage)
        alternate[stage] = {**summary(ws), "windows": ws}
        past[stage] = earlier(check, stage)
    gates = checks(proxy, six)
    base = six["initial"]
    gates.update(
        omit_2024=base["omit_year"]["2024"]["B-D"] > 0,
        six_revision=six["revision"]["pairs"]["B-D"]["net"] >= 0,
        beat_lead=base["pairs"]["B-Z"]["net"] > 0,
        separated=base["separated"]["net"] > 0,
        earliest=all(
            alternate["initial"]["pairs"][k]["net"] > 0 for k in ("B-D", "B-Z")
        ),
        early=past["initial"]["pairs"]["B-D"]["net"] > 0,
    )
    code = old["code_sha256"].copy()
    for module in ("run_city_volume_absorption", "city_volume_absorption"):
        path = f"scripts/analysis/{module}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    return {
        **old,
        "kind": "resale_volume_absorption_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": code,
        "extra_sha256": EXTRA_SHA,
        "inputs": {**old["inputs"], PRIOR.name: PRIOR_SHA},
        "publication_proxy": proxy,
        "six": six,
        "yangzhou": local,
        "alternate": alternate,
        "early": past,
        "checks": gates,
        "passed": all(gates.values()),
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
