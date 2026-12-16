"""Learn from mature corrections only; report static oracle ceilings separately."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_dual_study import compare, forecast, gates
from .city_rise_diagnostics import joint_summary
from .city_turn_gate import score
from .city_weekly_turnover import CITIES
from .run_city_cycle_stress import join
from .run_city_newhome_flow import NEW
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack
from .run_city_stock_pressure import STOCK
from .run_city_volume_chain import TABLE
from .run_city_weekly_turnover import DOCS, SOURCE

PROTOCOL = DOCS / "CITY_SIGNAL_POOL_PROTOCOL_20261213.md"
PROTOCOL_SHA = "cb6bed91c6a636146860649660f9ec9c0e5136f0cefbbc8ffc07f8634297ab9f"
LEDGERS = {
    "city-mortgage-option-20261213-v1.json": "1bd396222f79c40d736d22d0336dc4cf3479d522d7d87636f0a763bd497ca360",
    "city-newhome-resilience-20261213-v1.json": "8639b3c44fbcd1e887c9a6ccf38c7bb75bc86555660cb8bc50418d964fdbc02b",
    "city-market-tide-20261213-v1.json": "ef3ff606986e884ae9d11cb6a3c2b0061b35e3ef5986bcd0cd661ab793072fc8",
    "city-dual-brake-20261213-v1.json": "8d17b25f1ac11a007d52119960366f3156cd6dc4e95bb20aaa0a0af56a166d4d",
    "city-rebound-fade-20261213-v1.json": "057048482cfbd96d3cdde95d62d84c5da2528091b9b4a54294da6d90f4e4f26d",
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
        protocol = DOCS / (
            name[: -len("-20261213-v1.json")].upper().replace("-", "_")
            + "_PROTOCOL_20261213.md"
        )
        _verified(protocol, doc["protocol_sha256"])
        parents.append(doc)
    for path, h in code.items():
        _verified(ROOT / path, h)
    for path, h in inputs.items():
        _verified(OUTPUT_ROOT / path, h)
    if len(sources) != 4:
        raise ValueError("incomplete source coverage")
    for path, h in sources.items():
        _verified(path, h)
    module = "scripts/analysis/run_city_signal_pool.py"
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


def encode(cells: list[dict]) -> dict:
    a = cells[0]
    x = a["forecast_sign"]["X"]
    bits = []
    for c in cells:
        if (
            c["observed_pct"] != a["observed_pct"]
            or c["observed_sign"] != a["observed_sign"]
            or any(c["forecast_pct"][j] != a["forecast_pct"][j] for j in "UQTDZX")
        ):
            raise ValueError("unpaired signal")
        for j in "BMN":
            y = c["forecast_sign"][j]
            if y != x and (
                not x or y != -x or c["forecast_pct"][j] != -a["forecast_pct"]["X"] / 2
            ):
                raise ValueError("invalid amendment")
            bits.append("1" if y != x else "0")
    wide = "".join(bits)
    if len(wide) != 24:
        raise ValueError("incomplete signal set")
    return {"B": wide[::3], "M": wide[::3][:5], "N": wide}


def support(records: list, city: str, at: str) -> dict:
    totals: Counter[str] = Counter()
    for origin, ready, k, gain in records:
        if ready < at and k != city:
            totals[origin] += gain
    positive = sorted(t for t, x in totals.items() if x > 0)
    losses = sum(x < 0 for x in totals.values())
    distant = bool(
        positive
        and add_months(date.fromisoformat(positive[0]), 6)
        <= date.fromisoformat(positive[-1])
    )
    return {
        "wins": len(positive),
        "losses": losses,
        "change": distant and len(positive) > losses,
    }


def replay(proxies: list[dict], stage: str, prices: dict) -> dict:
    history: dict = defaultdict(list)
    batches = {}
    for name in proxies[0]:
        batches[name] = list(
            zip(*(p[name][stage]["windows"] for p in proxies), strict=True)
        )
    codes = {}
    for name, groups in batches.items():
        for group in groups:
            w = group[0]
            if any(
                any(z[j] != w[j] for j in (*DATES, "label_ready"))
                or z["cities"].keys() != w["cities"].keys()
                for z in group
            ):
                raise ValueError("unpaired clocks")
            for k, c in w["cities"].items():
                t = w["origin"]
                codes[t, k] = bits = encode([z["cities"][k] for z in group])
                x = c["forecast_sign"]["X"]
                if t < "2013-05" or not x:
                    continue
                truth = c["observed_sign"]
                if not truth or w["label_ready"] <= w["issued_on"]:
                    raise ValueError("invalid outcome or release")
                for key, code in bits.items():
                    if "1" in code:
                        history[key, code, x].append(
                            (t, w["label_ready"], k, -truth * x)
                        )
    result = {}
    for name, groups in batches.items():
        rows = []
        for group in groups:
            w = group[0]
            cells = {}
            for k, c in w["cities"].items():
                bits = codes[w["origin"], k]
                x = c["forecast_sign"]["X"]
                votes = {
                    key: support(history.get((key, code, x), []), k, w["issued_on"])
                    for key, code in bits.items()
                }
                f = {**c["forecast_pct"], "B": c["forecast_pct"]["X"]}
                cells[k] = forecast(
                    f,
                    (votes["B"]["change"], votes["M"]["change"], votes["N"]["change"]),
                    codes=bits,
                    support=votes,
                )
            call = {**{j: w[j] for j in DATES}, "cities": cells}
            rows.append(score(prices[name], call, w))
        panel = pack(rows, proxies[0][name][stage])
        panel["vs_peer"] = compare(rows)
        result[name] = panel
    return result


def ceiling(rows: list[tuple[str, dict]], key: str) -> dict:
    counts: Counter[tuple] = Counter()
    seen: Counter[tuple] = Counter()
    touched: Counter[int] = Counter()
    missed: Counter[int] = Counter()
    annual: dict = defaultdict(Counter)
    for t, c in rows:
        bit = c["codes"][key]
        x = c["forecast_sign"]["X"]
        y = c["observed_sign"]
        if x * y < 0:
            missed[y] += 1
        if "1" in bit:
            counts[bit, x] -= x * y
            seen[bit, x] += 1
            annual[t[:4]][bit, x] -= x * y
            if x * y < 0:
                touched[y] += 1
    return {
        "n": len(rows),
        "codes": len(counts),
        "singletons": sum(x == 1 for x in seen.values()),
        "missed": dict(missed),
        "touched": dict(touched),
        "ceiling": sum(max(v, 0) for v in counts.values()),
        "without_year": {
            y: sum(max(0, v - annual[y][k]) for k, v in counts.items())
            for y in sorted({t[:4] for t, c in rows})
        },
    }


def diagnostics(ws: list[dict]) -> dict:
    rows = [(w["origin"], k, c) for w in ws for k, c in w["cities"].items()]
    recent = [r for r in rows if "2022" <= r[0][:4] <= "2025"]
    return {
        name: {j: ceiling([(t, c) for t, k, c in part], j) for j in "BMN"}
        for name, part in (
            ("all", rows),
            ("2022_2025", recent),
            ("others", [r for r in recent if r[1] not in CITIES]),
        )
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    meta, parents = verified()
    clock, _, prices, _ = inputs()
    if meta["first_retrieval"] != clock["first_retrieval"]:
        raise ValueError("changed retrieval")
    proxy: dict = {k: {} for k in parents[0]}
    joint = {}
    for stage in ("initial", "revision"):
        for name, p in replay(parents, stage, prices).items():
            proxy[name][stage] = p
        ws = join(proxy, stage)
        joint[stage] = {
            **joint_summary(proxy, stage),
            "vs_peer": compare(ws),
            "oracle_only": diagnostics(ws),
        }
    results = gates(proxy, joint)
    return {
        **meta,
        "seed": clock["seed"],
        "draws": clock["draws"],
        "kind": "signal_pool_v1",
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
