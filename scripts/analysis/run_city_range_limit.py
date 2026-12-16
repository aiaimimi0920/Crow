"""Count feasible veto tables and horizons, never select or emit an optimum."""

from __future__ import annotations

import argparse
import json
from bisect import bisect_left
from collections import Counter
from datetime import date
from hashlib import sha256
from itertools import product
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction_metrics import error, hit
from .city_equity_source import Quotes, load, relative
from .city_five_panels import PRIMARY
from .city_rolling import EPSILON_PP
from .run_city_equity import BUNDLE
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_RANGE_LIMIT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "bce6f999f71c47490e849454f1a94b01641b544bed0ffcfd4098aac7f0c383d3"
LEDGER = OUTPUT_ROOT / "city-range-equity-20261213-v1.json"
LEDGER_SHA = "fcbc0523556619f60e702f0dd9ba239deb361bfadf42800fb03939415186106a"
OMIT = {"2015", "2021", "2023"}


def evidence(q: Quotes, issued: date, h: int) -> tuple[int, ...] | None:
    stop = bisect_left(q.dates, issued) - 1
    if issued > q.dates[-1] or h < 1:
        raise ValueError("invalid quote horizon or clock")
    if stop < h:
        return None
    start, end = q.dates[stop - h], q.dates[stop]
    values = set()
    for a in (q.daily[start], q.monthly.get(start, q.daily[start])):
        for b in (q.daily[end], q.monthly.get(end, q.daily[end])):
            x, y = ((j > i) - (j < i) for i, j in zip(a, b, strict=True))
            values.add((x, y, relative(a, b)))
    return values.pop() if len(values) == 1 else ()


def opportunities(rows: list[dict]) -> list[dict]:
    items = []
    for w in rows:
        for c in w["cities"].values():
            p = c["forecast_pct"]
            if p["Q"] == p["T"]:
                if p["B"] != p["Q"]:
                    raise ValueError("unexpected extension")
                continue
            if p["T"] != -p["Q"] / 2 or p["B"] not in (p["T"], p["Q"]):
                raise ValueError("unexpected reversal")
            items.append(
                {
                    "month": w["origin"][:7],
                    "date": date.fromisoformat(w["issued_on"]),
                    "q": c["forecast_sign"]["Q"],
                    "y": c["observed_sign"],
                    "net": int(hit(c, "T")) - int(hit(c, "Q")),
                    "error": error(c, "T") - error(c, "Q"),
                    "restored": p["B"] == p["Q"],
                }
            )
    return items


def upper(items: list[dict], keys: list[tuple]) -> dict:
    groups: Counter[str] = Counter()
    for row, key in zip(items, keys, strict=True):
        if row["month"][:4] not in OMIT and key:
            groups[",".join(map(str, key))] -= row["net"]
    return {
        "by_key": dict(sorted(groups.items())),
        "upper": sum(max(v, 0) for v in groups.values()),
    }


def constraints(items: list[dict], veto: list[bool], initial: bool) -> tuple[bool, ...]:
    kept = [x for x, v in zip(items, veto, strict=True) if not v]

    def delta(rows: list[dict]) -> int:
        return sum(x["net"] for x in rows)

    first = delta(kept) - delta(items) >= int(initial)
    second = all_periods = robust = True
    if initial:
        others = delta([x for x in items if x["month"][:4] not in OMIT])
        second = delta([x for x in kept if x["month"][:4] not in OMIT]) > max(others, 0)
        robust = (
            delta([x for x in kept if x["month"][:4] not in {"2021", "2023"}]) > 0
            and delta([x for x in kept if "2014-12" <= x["month"] <= "2015-05"]) >= 0
        )
    for recent in (False, True):
        rows = [x for x in kept if not recent or x["month"] >= "2020-07"]
        stats = items[0]["totals"][recent]
        n, up, down = stats
        a, b = (delta([x for x in rows if x["y"] == s]) for s in (1, -1))
        all_periods &= (
            delta(rows) >= int(initial)
            and a * down + b * up >= 0
            and sum(x["error"] for x in rows) <= n * EPSILON_PP
        )
        if initial:
            years: Counter[str] = Counter()
            for x in rows:
                years[x["month"][:4]] += x["net"]
            robust &= min(a, b) >= 0 and delta(rows) > max([0, *years.values()])
    return first, second, all_periods, robust


def cohort(group: dict) -> list[dict]:
    rows = group["windows"]
    items = opportunities(rows)
    totals = {}
    for recent in (False, True):
        actual = Counter(
            c["observed_sign"]
            for w in (rows[-70:] if recent else rows)
            for c in w["cities"].values()
        )
        totals[recent] = (actual.total(), actual[1], actual[-1])
    for x in items:
        x["totals"] = totals
    if not items:
        raise ValueError("empty amendment cohort")
    return items


def counts(cohorts: dict, tables: list[dict]) -> list[int]:
    result = [len(tables), 0, 0, 0, 0]
    for table in tables:
        checks = [
            constraints(rows, table[k], k.endswith("initial"))
            for k, rows in cohorts.items()
        ]
        for i, col in enumerate(zip(*checks, strict=True), 1):
            if not all(col):
                break
            result[i] += 1
    return result


def search(cohorts: dict, quotes: Quotes) -> dict:
    horizons = []
    history = {}
    missing: Counter[str] = Counter()
    for h in range(1, 127):
        keys: dict[str, list] = {}
        for name, rows in cohorts.items():
            keys[name] = []
            for x in rows:
                v = evidence(quotes, x["date"], h)
                if not v:
                    missing["absent" if v is None else "ambiguous"] += 1
                keys[name].append(tuple(t * x["q"] for t in (v or ())))
        table = {k: [v[:2] == (1, 1) for v in a] for k, a in keys.items()}
        if h == 63:
            history = keys
            if any(
                table[k] != [x["restored"] for x in xs] for k, xs in cohorts.items()
            ):
                raise ValueError("63-session reproduction failed")
        horizons.append(table)
    out = {
        "lookbacks": counts(cohorts, horizons),
        "unavailable_row_horizons": dict(missing),
    }
    for size in (2, 3):
        ks = {k: [x[:size] for x in v] for k, v in history.items()}
        patterns = sorted({v for values in ks.values() for v in values if v})
        tables = []
        for flags in product((False, True), repeat=len(patterns)):
            allowed = {v for v, f in zip(patterns, flags, strict=True) if f}
            tables.append({k: [v in allowed for v in vs] for k, vs in ks.items()})
        out[f"signs_{size}"] = {
            "counts": counts(cohorts, tables),
            "oracle_outside_three": {
                k: upper(rows, ks[k]) for k, rows in cohorts.items()
            },
        }
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for name, digest in old["inputs"].items():
        _verified(OUTPUT_ROOT / name, digest)
    code["scripts/analysis/run_city_range_limit.py"] = sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    quotes, _ = load(BUNDLE)
    cohorts = {
        f"{k}_{stage}": cohort(group)
        for k in PRIMARY
        for stage, group in old["publication_proxy"][k].items()
    }
    return {
        "kind": "resale_range_oracle_v1",
        "diagnostic_only": True,
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**old["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "counts_order": [
            "tried",
            "versus_T",
            "outside_three",
            "performance",
            "robustness",
        ],
        "opportunities": {k: len(v) for k, v in cohorts.items()},
        **search(cohorts, quotes),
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
