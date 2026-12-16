"""Replay the same-month allocation protocol against locked Z calls."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_five_panels import PRIMARY, load_inputs
from .city_rise_allocation import project, roll
from .city_rise_diagnostics import gates, joint_summary, summary
from .city_turn_gate import score
from .run_city_regime import _verified
from .run_city_weekly_turnover import DOCS, SOURCE, SOURCE_SHA

PROTOCOL = DOCS / "CITY_RISE_ALLOCATION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "b6491dd1ead791d849a88bd501d82c428aa913d06007a01e7a6a2ea189b11ef2"
PRIOR = OUTPUT_ROOT / "city-one-sided-market-20261213-v1.json"
PRIOR_SHA = "679046381aa8517d6a1118b683df6a6064cd9772f4463fda1dc978b9a199c5df"


def inputs() -> tuple[dict, dict, dict, dict]:
    _verified(SOURCE, SOURCE_SHA)
    old = json.loads(_verified(PRIOR, PRIOR_SHA))
    for k, h in old["code_sha256"].items():
        _verified(ROOT / k, h)
    for k, h in old["inputs"].items():
        _verified(OUTPUT_ROOT / k, h)
    meta, ref, prices, _, _ = load_inputs()
    if meta["retrieval"] != old["retrieval"] or SOURCE_SHA != old["source_sha256"]:
        raise ValueError("changed reference clock")
    code = old["code_sha256"].copy()
    for module in (
        "run_city_rise_allocation",
        "city_rise_allocation",
        "city_rise_diagnostics",
    ):
        path = f"scripts/analysis/{module}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    meta.update(
        code_sha256=code,
        inputs={**old["inputs"], PRIOR.name: PRIOR_SHA},
        source_sha256=SOURCE_SHA,
        first_retrieval=old["first_retrieval"],
    )
    return meta, ref, prices, old["publication_proxy"]


def pack(rows: list[dict], old: dict) -> dict:
    result: dict = {"windows": rows}
    for period, subset in (("all", rows), ("recent", rows[-70:])):
        g = summary(subset)
        if any(g["scores"][k] != old[period]["scores"][k] for k in "UQTDZ"):
            raise ValueError("changed baseline scores")
        result[period] = g
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    meta, ref, prices, history = inputs()
    proxy: dict = {k: {} for k in history}
    joint = {}
    for stage in ("initial", "revision"):
        fits = roll(ref, stage)
        for name, p in history.items():
            ws = p[stage]["windows"]
            calls = [project(prices[name], ref, w, fits) for w in ws]
            rows = [
                score(prices[name], call, w) for call, w in zip(calls, ws, strict=True)
            ]
            proxy[name][stage] = pack(rows, p[stage])
        joint[stage] = joint_summary(proxy, stage)
    results = gates(proxy, joint)
    for name in PRIMARY:
        quality = proxy[name]["initial"]["all"]["quality"]
        results[name + "_rank"] = (
            quality["B"]["equal_month"] > quality["M"]["equal_month"]
        )
    return {
        **meta,
        "kind": "resale_rise_allocation_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "publication_proxy": proxy,
        "joint": joint,
        "checks": results,
        "passed": all(results.values()),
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
