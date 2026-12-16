"""Audit marginal information in deposit signals, selecting whole reports only."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
from math import comb, fsum

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction import direction
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SAVING_ATTRIBUTION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "aed851c45ee5d07789a714c56fa15fda61a0f2be6f816803be9213b1c59f0df2"
INPUTS = {
    "city-saving-confirm-20261213-v1.json": "1678e9f5205e04ebf605a1779fd55e762a764447230a98b92378a78d31634fbc",
    "city-saving-release-20261213-v1.json": "73498d44c03dd396531f9e32ea94ec6683cfa10be3bd62897f807f95900c5e78",
}
STAGES = ("initial", "revision")
SIDES = ("up", "down", "both")


@dataclass(frozen=True)
class Change:
    month: str
    saving: int
    loan: int
    side: str
    net: int
    error: float


def align(a: dict, b: dict) -> list[Change]:
    if {k: v for k, v in a.items() if k != "cities"} != {
        k: v for k, v in b.items() if k != "cities"
    } or a["cities"].keys() != b["cities"].keys():
        raise ValueError("unmatched dates or cities")
    rows = []
    for city, c in a["cities"].items():
        old = b["cities"][city]
        f = c["forecast_pct"]
        n, y = f["N"], c["observed_pct"]
        flow = old["flow"]
        s, l = flow["saving"], flow["loan"]
        active = c["raw"] and s == l == -1
        if (
            any(c[k] != old[k] for k in ("observed_pct", "observed_sign"))
            or any(f[k] != old["forecast_pct"][k] for k in "NX")
            or f["B"] != (-n / 2 if active else n)
            or (c["left"] and c["right"]) != active
            or c["forecast_sign"]["N"] != direction(n)
            or c["observed_sign"] != direction(y)
        ):
            raise ValueError("unmatched baseline, label or confirmed change")
        if not c["raw"]:
            continue
        if not flow["end"] or direction(-n / 2) == 0 or f["X"] != n:
            raise ValueError("invalid price trigger")
        rows.append(
            Change(
                flow["end"],
                s,
                l,
                "up" if n < 0 else "down",
                -direction(n) * direction(y),
                abs(-n / 2 - y) - abs(n - y),
            )
        )
    return rows


def effects(rows: list[Change]) -> dict:
    return {
        "n": len(rows),
        "gained": sum(r.net == 1 for r in rows),
        "lost": sum(r.net == -1 for r in rows),
        "net": sum(r.net for r in rows),
        "error_sum_delta": fsum(r.error for r in rows),
    }


def selections(*pools: list[Change]) -> dict:
    # Each tuple coordinate is a decision time, never a sum across times.
    grouped: dict[str, list[list[Change]]] = {}
    signs: dict[str, int] = {}
    for i, rows in enumerate(pools):
        for r in rows:
            if r.loan != -1 or not r.saving:
                continue
            if signs.setdefault(r.month, r.saving) != r.saving:
                raise ValueError("conflicting deposit sign")
            grouped.setdefault(r.month, [[] for _ in pools])[i].append(r)
    picked = tuple(sorted(m for m in signs if signs[m] < 0))
    if comb(len(signs), len(picked)) > 1000000:
        raise ValueError("review enumeration budget")

    def score(keys: tuple[str, ...]) -> tuple:
        groups = [
            [grouped[k][i] for k in keys if grouped[k][i]] for i in range(len(pools))
        ]
        return (
            tuple(sum(r.net for g in gs for r in g) for gs in groups),
            tuple(sum(map(len, gs)) for gs in groups),
            tuple(map(len, groups)),
        )

    truth, size, active = score(picked)
    counts: dict[str, Counter] = {
        "all": Counter(),
        "same_rows": Counter(),
        "same_rows_and_active": Counter(),
    }
    for keys in combinations(sorted(signs), len(picked)):
        net, rows, reports = score(keys)
        counts["all"][net] += 1
        if rows == size:
            counts["same_rows"][net] += 1
            if reports == active:
                counts["same_rows_and_active"][net] += 1

    def describe(freq: Counter) -> dict:
        return {
            "total": freq.total(),
            "at_least": sum(
                v
                for k, v in freq.items()
                if all(a >= b for a, b in zip(k, truth, strict=True))
            ),
            "distribution": [{"net": k, "count": v} for k, v in sorted(freq.items())],
        }

    result = {k: describe(freq) for k, freq in counts.items()}
    return {
        "eligible": sorted(signs),
        "selected": picked,
        "net": truth,
        "rows": size,
        "active": active,
        **result,
    }


def audit(rows: list[Change]) -> dict:
    by_month: dict[str, list[Change]] = defaultdict(list)
    for r in rows:
        by_month[r.month].append(r)
    months = {}
    for m, group in sorted(by_month.items()):
        s, l = group[0].saving, group[0].loan
        if any((r.saving, r.loan) != (s, l) for r in group):
            raise ValueError("inconsistent report")
        months[m] = {"saving": s, "loan": l, **effects(group)}
    tests = selections(rows)
    selected = [months[m] for m in tests["selected"]]
    total = tests["net"][0]
    worst = min((total - d["net"] for d in selected), default=None)
    equal = (
        fsum(d["gained"] / d["n"] for d in selected) / len(selected)
        if selected
        else None
    )

    def informative(d: dict) -> bool:
        # True selection is not an alternative control.
        return d["total"] > 1 and 2 * (d["at_least"] - 1) <= d["total"] - 1

    return {
        "price": effects(rows),
        "saving": effects([r for r in rows if r.saving < 0]),
        "loan": effects([r for r in rows if r.loan < 0]),
        "loan_known": effects([r for r in rows if r.loan < 0 and r.saving]),
        "weak": effects([r for r in rows if r.saving == r.loan == -1]),
        "reports": months,
        "controls": tests,
        "worst_drop_one": worst,
        "equal_report_hit": equal,
        "supported": worst is not None
        and worst > 0
        and all(informative(tests[k]) for k in ("all", "same_rows")),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    confirm, release = [
        json.loads(_verified(OUTPUT_ROOT / k, h)) for k, h in INPUTS.items()
    ]
    p, d = confirm["publication_proxy"], release["publication_proxy"]
    if p.keys() != d.keys():
        raise ValueError("panel mismatch")
    panels: dict[str, dict[str, list[tuple[str, int, list[Change]]]]] = {}
    for name in p:
        panels[name] = {}
        for stage in STAGES:
            a, b = (source[name][stage]["windows"] for source in (p, d))
            panels[name][stage] = [
                (w["origin"], len(w["cities"]), align(w, z))
                for w, z in zip(a, b, strict=True)
            ]
    scopes: dict[str, dict] = {}
    for scope, n in (
        ("primary", 175),
        ("external", 156),
        ("joint", 156),
        ("recent", 70),
    ):
        names = [scope] if scope in panels else list(panels)
        views = {}
        for stage in STAGES:
            windows = [panels[k][stage][-n:] for k in names]
            if any(
                len(group) != n or [w[0] for w in group] != [w[0] for w in windows[0]]
                for group in windows
            ):
                raise ValueError("mismatched horizon")
            rows = [r for group in windows for _, _, changes in group for r in changes]
            views[stage] = {
                side: [r for r in rows if side == "both" or r.side == side]
                for side in SIDES
            }
            report: dict = {side: audit(rs) for side, rs in views[stage].items()}
            report["cross_side"] = sorted(
                report["up"]["reports"].keys() & report["down"]["reports"].keys()
            )
            report["denominator"] = sum(
                size for group in windows for _, size, _ in group
            )
            scopes.setdefault(scope, {})[stage] = report
        if scope == "joint":
            scopes[scope]["shared"] = {
                side: selections(*(views[t][side] for t in STAGES)) for side in SIDES
            }
    passed = all(
        scopes["joint"][t][side]["supported"] for t in STAGES for side in ("up", "down")
    )
    script = ROOT / "scripts/analysis/run_city_saving_attribution.py"
    return {
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": INPUTS,
        "code_sha256": {
            script.relative_to(ROOT).as_posix(): sha256(script.read_bytes()).hexdigest()
        },
        "saving_first_available_at": confirm["saving_first_available_at"],
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "passed": passed,
        "scopes": scopes,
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
