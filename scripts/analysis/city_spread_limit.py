"""Post-outcome attribution only. Never return an oracle forecast or selected scale."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SPREAD_LIMIT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "81bf0941a31425974102eb4fb08aed50cd84901d045c973b73f841e6c3728091"
SOURCE = OUTPUT_ROOT / "city-spread-20261213-v1.json"
SOURCE_SHA = "5b250f7c6b6ebbb39a466c516c8877330a778bb732924304408dca97970770e1"
Event = tuple[str, int, int, Fraction]


def threshold(p: Fraction, a: Fraction, b: Fraction) -> Fraction | None:
    if a * p >= 0 or b * p >= 0:
        return None
    return min(abs(a), abs(b)) / abs(p)


def analyze(
    windows: list[dict], group: str, events: dict[Fraction, list[Event]]
) -> dict:
    counts: Counter[str] = Counter()
    for w in windows:
        fit = w["fit"]
        if not fit:
            continue
        p = Fraction(fit["centers_pct"]["3"])
        actual = Fraction(w["observed_market_pct"])
        for c in w["cities"].values():
            q = c["forecast_sign"]["Q"]
            if q * p <= 0:
                if c["forecast_sign"]["B"] != q:
                    raise ValueError("unexplained amendment")
                continue
            counts["eligible"] += 1
            y = Fraction(c["observed_pct"])
            truth = c["observed_sign"]
            if truth not in (-1, 1) or truth * y <= 0:
                raise ValueError(
                    "flat or inconsistent outcome requires separate accounting"
                )
            relative = y - actual
            a, b = (
                Fraction(fit["slopes"][h]) * Fraction(c["spread_pp"][h])
                for h in ("3", "6")
            )
            limit = threshold(p, a, b)
            bound = min(-q * a, -q * b)
            flip = bound > abs(p)
            if flip != (c["forecast_sign"]["B"] != q):
                raise ValueError("decimal reconstruction changed a decision")
            if truth != q:
                market = "same" if q * actual > 0 else "other"
                state = "reachable" if limit else "unreachable"
                counts[f"miss_{market}_{state}"] += 1
            if flip and q * relative < 0 and truth == q:
                counts["relative_right_but_lost"] += 1
            for key, condition in (
                ("original", flip),
                ("market_only", bound > abs(actual)),
                ("spread_only", -q * relative > abs(p)),
                ("both", -q * relative > abs(actual)),
            ):
                if condition:
                    counts[key + ("_gained" if truth != q else "_lost")] += 1
            if limit:
                old = Fraction(c["forecast_pct"]["Q"])
                delta = abs(-old / 2 - y) - abs(old - y)
                events[limit].append((group, truth, 1 if truth != q else -1, delta))
    return dict(counts)


def sweep(groups: list[str], events: dict[Fraction, list[Event]]) -> dict:
    main = [k for k in groups if k.split("/")[0] in ("primary", "external")]
    totals = {k: {-1: 0, 1: 0} for k in groups}
    error = {k: Fraction(0) for k in groups}
    upper = dict.fromkeys(groups, 0)
    passes = {"hits": 0, "both_directions": 0, "with_mae": 0}
    # Each step adds the complete tie group just below its strict breakpoint.
    for cost in [None, *sorted(events, reverse=True)]:
        if cost is not None:
            for k, truth, net, diff in events[cost]:
                totals[k][truth] += net
                error[k] += diff
        net_hits = {k: sum(v.values()) for k, v in totals.items()}
        for k in groups:
            upper[k] = max(upper[k], net_hits[k])
        if all(net_hits[k] >= int("/initial/" in k) for k in main):
            passes["hits"] += 1
            if all(min(totals[k].values()) >= 0 for k in main):
                passes["both_directions"] += 1
                passes["with_mae"] += int(all(error[k] <= 0 for k in main))
    return {
        "sets": len(events) + 1,
        "separate_upper_net": upper,
        "shared_passes": passes,
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    data = json.loads(_verified(SOURCE, SOURCE_SHA), parse_float=Decimal)
    events: dict[Fraction, list[Event]] = defaultdict(list)
    result = {}
    for name, panel in data["publication_proxy"].items():
        for stage, group in panel.items():
            for period, rows in (
                ("all", group["windows"]),
                ("recent", group["windows"][-70:]),
            ):
                key = f"{name}/{stage}/{period}"
                stats = analyze(rows, key, events)
                prev = group[period]["pairs"]["B-Q"]
                if any(
                    stats.get("original_" + k, 0) != prev[k] for k in ("gained", "lost")
                ):
                    raise ValueError(
                        "counterfactual does not reproduce original changes"
                    )
                result[key] = stats
    return {
        "kind": "post_outcome_spread_attribution_v1",
        "uses_future_outcomes": True,
        "forecast_accuracy": None,
        "protocol_sha256": PROTOCOL_SHA,
        "source_sha256": SOURCE_SHA,
        "analysis_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "counts_nonzero": result,
        "scale_diagnostic": sweep(list(result), events),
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
