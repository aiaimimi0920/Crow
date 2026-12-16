"""Frozen-clock study of Beijing paired buyer and seller entries."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import safe_output

from .city_paired_study import summarize
from .city_resale_buyerflow import (
    ARMS,
    MANIFEST,
    MANIFEST_SHA,
    READER,
    READER_SHA,
    records,
    replay,
)
from .city_resale_modelclash import stress
from .city_reversal_metrics import paired
from .run_city_resale_peakcover import panels
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-driftbank-20261215-v1.json"
PARENT_SHA = "fa4590d5fb653df8759204fe86be6543b0ecb80b4c01a8afde1f253b71a3ad91"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BUYERFLOW_PROTOCOL_20261215.md"
PROTOCOL_SHA = "460ae52252e54070b4d9742698e688e547edff41d06443bf737735558cd91b27"
ACQUIRED = "2026-12-15T00:54:47.5901985+08:00"
PAIRS = tuple(a + "-K" for a in ARMS) + ("S-N", "K-N")


def evaluate(rows, prior):
    out = {}
    gates = {}
    for tag, batch in (("all", rows), ("recent", rows[-70:])):
        z = summarize(batch, PAIRS)
        if any(z["scores"][a] != prior[tag]["scores"][a] for a in "KN"):
            raise ValueError("different same-origin controls")
        gates[tag] = all(
            z["pairs"][p]["net"] > 0 and z["pairs"][p]["mae_delta_pp"] <= 0
            for p in ("S-N", "S-K")
        )
        out[tag] = z
    z = out["all"]
    s = out["stress"] = stress(rows, "S", "K")
    if "北京" in rows[0]["cities"]:
        out["ledger"] = [
            [
                w["origin"],
                w["issued_on"],
                w["reports"],
                w["votes"],
                c["forecast_pct"]["K"],
                c["observed_pct"],
            ]
            for w in rows
            if w["reports"]
            for c in [w["cities"]["北京"]]
        ]
        out["segments"] = [
            paired(
                [w["cities"]["北京"] for w in rows if (w["origin"] < "2016") == early],
                "S",
                "K",
            )
            for early in (True, False)
        ]
        gates["segments"] = all(v["net"] > 0 for v in out["segments"])
        gates["controls"] = all(s["net"] > z["pairs"][a + "-K"]["net"] for a in "BDL")
        gates["stress"] = min(s["spaced"], s["drop_two"]) > 0
        gates["intervals"] = all(
            v["S-K"]["hit_delta_pp"][0] > 0 for v in z["intervals"].values()
        )
    return {**out, "gates": gates}


def build(groups):
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, MANIFEST: MANIFEST_SHA})
    doc["code_sha256"][READER] = READER_SHA
    results = {}
    for s, k, rows, _, _ in panels(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= ACQUIRED[:10]:
            raise ValueError("review news retrieval overlap")
        group = results.setdefault(s, {"checks": {}, "results": {}})
        z = evaluate(replay(rows, groups), doc["publication_proxy"][s]["results"][k])
        group["results"][k] = z
        if k == "primary":
            if [r[0] for r in z["ledger"]] != sorted(groups):
                raise ValueError("unmatched news calendar")
            group["checks"]["primary"] = all(z["gates"].values())
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_buyerflow"
    )
    out.update(news_available_at=ACQUIRED, independent_city_verified=False)
    return out


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--verify-cache", type=Path)
    parser.add_argument("--output")
    args = parser.parse_args()
    if not args.output and not args.verify_cache:
        parser.error("specify --verify-cache or --output")
    groups = records(args.verify_cache)
    print("news windows", len(groups), "cache checked", args.verify_cache is not None)
    if args.output:
        path = safe_output(args.output)
        raw = (
            json.dumps(build(groups), ensure_ascii=False, allow_nan=False, indent=2)
            + "\n"
        ).encode()
        with path.open("xb") as file:
            file.write(raw)
        print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
