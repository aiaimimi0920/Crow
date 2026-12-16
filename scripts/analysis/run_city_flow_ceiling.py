"""Oracle bounds on locked flow decisions. Never issue or select a forecast."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_trend import DATES
from .city_five_panels import PRIMARY
from .city_newhome_source import TARGETS
from .city_weekly_turnover import CITIES
from .run_city_cycle_stress import join
from .run_city_newhome_flow import NEW
from .run_city_regime import _verified
from .run_city_stock_pressure import STOCK
from .run_city_volume_chain import TABLE
from .run_city_weekly_turnover import DOCS, SOURCE

PROTOCOL = DOCS / "CITY_FLOW_CEILING_PROTOCOL_20261213.md"
PROTOCOL_SHA = "09cd8a5b0b5136d48958b78f4db761fdaba98e76521828c428a6c0352cc193e1"
LEDGERS = {
    "city-newhome-flow-20261213-v1.json": "7ba120ac1b88d25b18a41486cebee11bc8753675183c065bc2d042e5fae0c49e",
    "city-resale-mix-20261213-v1.json": "40b4c29f43e31882ea73ebbd194067483bc466bb99f382af2409044b92badb12",
    "city-stock-pressure-20261213-v1.json": "3e057d842dfcfae3abde1218a0ed0a6bd7c471fffa2fae4f63709cb4fbf2fce1",
}


def verified() -> tuple[dict, list[dict]]:
    parents = []
    code: dict = {}
    inputs = LEDGERS.copy()
    sources: dict = {}
    for name, h in LEDGERS.items():
        doc = json.loads(_verified(OUTPUT_ROOT / name, h))
        if doc["verified_forecast_accuracy"] is not None:
            raise ValueError("review mature outcomes")
        for path, digest in doc["code_sha256"].items():
            if code.setdefault(path, digest) != digest:
                raise ValueError("inconsistent source code")
        for path, digest in doc["inputs"].items():
            if inputs.setdefault(path, digest) != digest:
                raise ValueError("inconsistent source inputs")
        for path, key in (
            (NEW, "newhome"),
            (STOCK, "stock"),
            (TABLE, "chain"),
            (SOURCE, "source"),
        ):
            digest = doc.get(key + "_sha256")
            if digest and sources.setdefault(path, digest) != digest:
                raise ValueError("inconsistent fact table")
        parents.append(doc)
    for path, h in code.items():
        _verified(ROOT / path, h)
    for path, h in inputs.items():
        _verified(OUTPUT_ROOT / path, h)
    if len(sources) != 4:
        raise ValueError("incomplete source coverage")
    for path, h in sources.items():
        _verified(path, h)
    module = "scripts/analysis/run_city_flow_ceiling.py"
    code[module] = sha256((ROOT / module).read_bytes()).hexdigest()
    keys = (
        "retrieval",
        "first_retrieval",
        "historical_vintage_verified",
        "verified_forecast_accuracy",
    )
    if any(d[k] != parents[0][k] for d in parents for k in keys):
        raise ValueError("different clocks")
    return {
        **{k: parents[0][k] for k in keys},
        "code_sha256": code,
        "inputs": inputs,
        "facts": {k.name: v for k, v in sources.items()},
    }, [d["publication_proxy"] for d in parents]


def event(city: str, day: str, cells: tuple[dict, ...]) -> dict | None:
    a, b, c = cells
    if any(
        d["forecast_pct"]["X"] != a["forecast_pct"]["X"]
        or d["observed_pct"] != a["observed_pct"]
        or d["observed_sign"] != a["observed_sign"]
        for d in cells
    ):
        raise ValueError("not a paired forecast")
    if a["forecast_sign"]["X"] != -1:
        return None
    any_input = any((a["now"], b["resale"], b["newhome"], c["now"]))
    ready = bool(
        (a["now"] and a["old"])
        or (b["resale"] and b["newhome"])
        or (c["now"] and c["old"])
    )
    code = "".join(str(int(d["forecast_sign"]["B"] == 1)) for d in cells)
    wide = any(d["forecast_sign"][k] == 1 for d in cells for k in "BMN")
    if (wide and not ready) or a["observed_sign"] not in (-1, 1):
        raise ValueError("unscorable event")
    return {
        "day": day,
        "city": city,
        "truth": a["observed_sign"],
        "code": code,
        "wide": wide,
        "ready": ready,
        "any": any_input,
    }


def events(proxies: list[dict], stage: str) -> list[dict]:
    batches = [join(p, stage)[-52:-4] for p in proxies]
    out = []
    for group in zip(*batches, strict=True):
        w = group[0]
        if any(
            a["origin"] != w["origin"] or a["cities"].keys() != w["cities"].keys()
            for a in group
        ):
            raise ValueError("unpaired dates")
        for k in w["cities"]:
            row = event(k, w["origin"], tuple(a["cities"][k] for a in group))
            if row:
                out.append(row)
    for name, p in proxies[0].items():
        for other in proxies[1:]:
            for a, b in zip(
                p[stage]["windows"][-52:-4],
                other[name][stage]["windows"][-52:-4],
                strict=True,
            ):
                if any(a[k] != b[k] for k in (*DATES, "label_ready")):
                    raise ValueError("unpaired clocks")
    return out


def bounds(rows: list[dict]) -> tuple[dict, list[int]]:
    def describe(side: int) -> dict:
        cs = [c for c in rows if c["truth"] == side]
        return {
            "n": len(cs),
            "no_city": sum(c["city"] not in TARGETS for c in cs),
            "no_input": sum(c["city"] in TARGETS and not c["any"] for c in cs),
            "any": sum(c["any"] for c in cs),
            "ready": sum(c["ready"] for c in cs),
            "wide": sum(c["wide"] for c in cs),
            "triggered": sum(c["code"] != "000" for c in cs),
            "codes": dict(Counter(c["code"] for c in cs)),
        }

    scores = []
    for omit in ("", "2022", "2023", "2024", "2025"):
        gains = [0] * 8
        for c in rows:
            if c["day"][:4] != omit:
                gains[int(c["code"], 2)] += c["truth"]
        scores.append(
            [
                sum(gains[i + 1] for i in range(7) if mask & (1 << i))
                for mask in range(128)
            ]
        )
    return {
        "missed": describe(1),
        "correct": describe(-1),
        "ceiling": max(scores[0]),
        "best_worst": max(map(min, zip(*scores[1:], strict=True))),
        "per_omission": [max(s) for s in scores[1:]],
        "positive": sum(v > 0 for v in scores[0]),
    }, scores[0]


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    meta, proxies = verified()
    groups = {k: set(proxies[0][k]["initial"]["windows"][0]["cities"]) for k in PRIMARY}
    cities = set(join(proxies[0], "initial")[0]["cities"])
    groups.update(joint=cities, six=set(CITIES), others=cities - set(CITIES))
    results = {}
    for stage in ("initial", "revision"):
        rows = events(proxies, stage)
        totals = {}
        scores = {}
        for name, subset in groups.items():
            totals[name], scores[name] = bounds(
                [r for r in rows if r["city"] in subset]
            )
        both = sum(
            x > 0 and y > 0
            for x, y in zip(scores["primary"], scores["external"], strict=True)
        )
        results[stage] = {
            "groups": totals,
            "both_positive": both,
            "misses": [r for r in rows if r["truth"] == 1],
        }
    return {
        **meta,
        "kind": "resale_flow_ceiling_diagnostic_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "oracle_only": True,
        "publication_proxy": results,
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
