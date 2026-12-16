"""Learn which direction to trust on disagreement from mature out-of-panel data."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict, deque
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_reversal_metrics import paired
from .run_city_funds_downside import summarize
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_regime import _verified

PROTOCOL = (
    ROOT / "docs/analysis/six-month/CITY_MATURE_DISAGREEMENT_PROTOCOL_20261213.md"
)
PROTOCOL_SHA = "bfaded64326f872911bfa152de8670317589adda76cf175d43c6ce7b632f9cc5"
PARENT = OUTPUT_ROOT / "city-saving-confirm-20261213-v1.json"
PARENT_SHA = "1678e9f5205e04ebf605a1779fd55e762a764447230a98b92378a78d31634fbc"


def pattern(c: dict) -> str:
    return "".join("-0+"[c["forecast_sign"][k] + 1] for k in "UQTDZXBN")


def contested(key: str) -> bool:
    return (key[-1] == "+" and "-" in key) or (key[-1] == "-" and "+" in key)


def votes(months: dict[int, list[int]]) -> dict:
    kept = []
    last = None
    for m in sorted(months):
        if last is None or m - last >= 6:
            total = sum(months[m])
            kept.append((total > 0) - (total < 0))
            last = m
    return {
        "periods": len(kept),
        "balance": sum(kept),
        "rows": sum(map(len, months.values())),
        "raw": sum(sum(v) for v in months.values()),
    }


def route(c: dict, history: dict) -> dict:
    key = pattern(c)
    f = c["forecast_pct"]
    x, n = f["X"], f["N"]
    alt = x if x != n else -n / 2
    if contested(key) and direction(alt) * direction(n) != -1:
        raise ValueError("invalid alternative")
    b = alt if contested(key) and history["balance"] > 1 else n
    m = alt if contested(key) and history["raw"] > 1 else n
    values = {**{k: f[k] for k in "UQTDZXN"}, "B": b, "M": m}
    return {
        "forecast_pct": values,
        "forecast_sign": {k: direction(v) for k, v in values.items()},
        "ranks": {},
        "pattern": key,
        "history": history,
    }


def schedule(proxy: dict, name: str, stage: str) -> dict:
    pending = deque(
        sorted(
            (
                w
                for panel, view in proxy.items()
                if panel != name
                for w in view[stage]["windows"]
            ),
            key=lambda w: w["label_ready"],
        )
    )
    past: dict[str, dict[int, list[int]]] = defaultdict(lambda: defaultdict(list))
    result = {}
    previous = ""
    for w in proxy[name][stage]["windows"]:
        at = w["issued_on"]
        if at <= previous:
            raise ValueError("non-increasing issue date")
        previous = at
        while pending and pending[0]["label_ready"] < at:
            old = pending.popleft()
            if old["origin"] >= w["origin"] or old["target_month"] >= at[:7]:
                raise ValueError("invalid maturity")
            t = date.fromisoformat(old["origin"])
            for city, c in old["cities"].items():
                if city in w["cities"]:
                    raise ValueError("overlapping validation panels")
                key = pattern(c)
                if contested(key):
                    past[key][t.year * 12 + t.month].append(
                        -c["forecast_sign"]["N"] * c["observed_sign"]
                    )
        info = {key: votes(data) for key, data in past.items()}
        for city, c in w["cities"].items():
            result[w["origin"], at, w["reference_month"], city] = route(
                c, info.get(pattern(c), votes({}))
            )
    return result


def ceiling(cs: list[dict]) -> dict:
    grouped: Counter[str] = Counter()
    for c in cs:
        if contested(c["pattern"]):
            grouped[c["pattern"]] -= c["observed_sign"] * c["forecast_sign"]["N"]

    def errors(s: int) -> dict:
        wrong = [
            c for c in cs if c["observed_sign"] == s and c["forecast_sign"]["N"] != s
        ]
        return {
            "missed": len(wrong),
            "available": sum(contested(c["pattern"]) for c in wrong),
            "flat": sum(c["forecast_sign"]["N"] == 0 for c in wrong),
            "fixed": sum(c["forecast_sign"]["B"] == s for c in wrong),
            "lost": sum(
                c["observed_sign"] == s == c["forecast_sign"]["N"]
                and c["forecast_sign"]["B"] != s
                for c in cs
            ),
        }

    return {
        "up": errors(1),
        "down": errors(-1),
        "n": len(cs),
        "contested": sum(contested(c["pattern"]) for c in cs),
        "net_by_pattern": dict(grouped),
        "oracle_net": sum(max(v, 0) for v in grouped.values()),
        "B": paired(cs, "B", "N"),
        "M": paired(cs, "M", "N"),
    }


def focus(ws: list[dict]) -> dict:
    return {
        **summarize(ws),
        "outside_two": paired(
            [
                c
                for w in ws
                if w["origin"][:4] not in ("2014", "2021")
                for c in w["cities"].values()
            ],
            "B",
            "N",
        ),
        "all_limits": ceiling([c for w in ws for c in w["cities"].values()]),
        "recent_limits": ceiling([c for w in ws[-70:] for c in w["cities"].values()]),
        "beijing_recent": ceiling([w["cities"]["北京"] for w in ws[-70:]]),
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    source = parent["publication_proxy"]
    calls: dict = {}
    for name in source:
        for stage in ("initial", "revision"):
            table = schedule(source, name, stage)
            if calls.keys() & table.keys():
                raise ValueError("duplicate issue")
            calls.update(table)

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        output = {}
        for city, c in w["cities"].items():
            cell = calls.pop((w["origin"], w["issued_on"], w["reference_month"], city))
            if any(
                cell["forecast_pct"][k] != c["forecast_pct"]["B" if k == "X" else k]
                for k in "UQTDZX"
            ):
                raise ValueError("changed historical inputs")
            output[city] = cell
        return output

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_mature_disagreement", rule, focus)
    if calls:
        raise ValueError("unused calls")
    events(doc)
    for field in ("inputs", "code_sha256"):
        doc[field].update(parent[field])
    doc["inputs"][PARENT.name] = PARENT_SHA
    for field in (
        "saving_first_available_at",
        "inventory_available_at",
        "credit_first_available_day",
    ):
        doc[field] = parent[field]
    for stage, g in doc["joint"].items():
        doc["checks"][stage + "_outside_two"] = g["focus"]["outside_two"]["net"] > 0
        for p in doc["publication_proxy"].values():
            windows = p[stage]["windows"]
            p[stage]["limits"] = {
                key: ceiling([c for w in group for c in w["cities"].values()])
                for key, group in (("all", windows), ("recent", windows[-70:]))
            }
    return gates(doc)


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
