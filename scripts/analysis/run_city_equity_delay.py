"""Audit equity vote timing with fixed lags and cyclic schedule placebos."""

from __future__ import annotations

import argparse
import json
from bisect import bisect_left
from hashlib import sha256
from math import fsum
from typing import NamedTuple

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .run_city_equity import BUNDLE
from .run_city_equity_clock import DUAL, PACE, RANGE
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-equity-clock-20261213-v1.json"
PARENT_SHA = "7685d46a167cdac25ceb7322df7e536fa108bc6b03c38d2da00ddd9348e9c9bb"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_EQUITY_DELAY_PROTOCOL_20261213.md"
PROTOCOL_SHA = "805867a9dceafb528fa13a675eaf3c3325ca6554746584f685f986008c6b3542"


class Opportunity(NamedTuple):
    month: int
    origin: str
    city: str
    group: str
    close: int
    side: int
    kept: bool
    net: int
    error_change: float
    observed: float


def closes(parent: dict) -> tuple:
    key = BUNDLE.name + "/index.json"
    index = json.loads(_verified(BUNDLE / "index.json", parent["inputs"][key]))
    series = []
    for code in ("399393", "399317"):
        both = []
        for freq in ("day", "month"):
            name = f"{code}-{freq}.json"
            data = json.loads(_verified(BUNDLE / name, index[name]["sha256"]))["data"]
            if data["indexCode"] != code or data["item"][5] != "close":
                raise ValueError("unexpected quote table")
            both.append({row[0]: row[5] for row in data["data"]})
        series.append(both)
    days = sorted(series[0][0])
    if days != sorted(series[1][0]) or len(days) != 3325:
        raise ValueError("quote coverage mismatch")
    votes = []
    for start, stop in zip(days[:-63], days[63:], strict=True):
        sides = []
        for daily, monthly in series:
            possible = {
                (b > a) - (b < a)
                for a in (daily[start], monthly.get(start, daily[start]))
                for b in (daily[stop], monthly.get(stop, daily[stop]))
            }
            sides.append(possible.pop() if len(possible) == 1 else None)
        votes.append(tuple(sides))
    return days[63:], votes


def supports(votes: list, index: int, side: int) -> bool:
    if index < 0 or None in votes[index]:
        raise ValueError("missing or ambiguous stock direction")
    return votes[index] == (side, side)


def lagged(gaps: list[int], shift: int) -> list[int]:
    if not 0 <= shift < len(gaps) or min(gaps) < 0:
        raise ValueError("invalid trading gaps")
    return gaps[shift:] + gaps[:shift]


def prepare(docs: list, days: list, votes: list, stage: str) -> tuple:
    initial = stage == "initial"
    schedule = docs[0]["primary"]
    prior = None
    offsets = {}
    for a, b in zip(
        schedule["initial"]["windows"], schedule["revision"]["windows"], strict=True
    ):
        first, second = [bisect_left(days, w["issued_on"]) - 1 for w in (a, b)]
        if prior is not None:
            offsets[a["origin"]] = (
                (first, first - prior) if initial else (second, second - first)
            )
        prior = second
    months = list(offsets)[-156:]
    gaps = [offsets[t][1] for t in months]
    samples = []
    for group in docs[0]:
        for w, s, m in zip(*(p[group][stage]["windows"] for p in docs), strict=True):
            t = w["origin"]
            for k, c in w["cities"].items():
                f = c["forecast_pct"]
                stock = s["cities"][k]["forecast_pct"]
                market = m["cities"][k]["forecast_pct"]
                q = f["Q"]
                if not q or stock["T"] == q or market["L"] != q:
                    continue
                n = f["B"]
                if {f[j] for j in "TDZXNB"} != {stock["B"]}:
                    continue
                if t < months[0]:
                    raise ValueError("unscored early exposure")
                idx = offsets[t][0]
                side = 1 if q > 0 else -1
                if n != (q if supports(votes, idx, side) else -q / 2):
                    raise ValueError("unmatched current vote")
                alt = -q / 2 if n == q else q
                y = c["observed_pct"]
                net = int(alt * y > 0) - int(n * y > 0)
                samples.append(
                    Opportunity(
                        months.index(t),
                        t,
                        k,
                        group,
                        idx,
                        side,
                        n == q,
                        net,
                        abs(alt - y) - abs(n - y),
                        y,
                    )
                )
    return gaps, samples


def score(samples: list[Opportunity], votes: list, lags: list) -> tuple:
    if min(lags) < 0:
        raise ValueError("future close")
    changes = [
        x for x in samples if supports(votes, x.close - lags[x.month], x.side) != x.kept
    ]

    def summary(data: list[Opportunity], n: int) -> dict:
        return {
            "n": n,
            "changes": len(data),
            "net": sum(x.net for x in data),
            "up": sum(x.net for x in data if x.observed > 0),
            "down": sum(x.net for x in data if x.observed < 0),
            "mae_delta_pp": fsum(x.error_change for x in data) / n,
        }

    return {(x.origin, x.city) for x in changes}, {
        "primary": summary([x for x in changes if x.group == "primary"], 700),
        "external": summary([x for x in changes if x.group == "external"], 1872),
        "joint": summary(changes, 8112),
        "recent": summary([x for x in changes if x.origin >= "2020-07"], 3640),
        "without_july": summary(
            [x for x in changes if not x.origin.startswith("2015-07")], 8060
        ),
    }


def study(parent: dict, docs: list, days: list, votes: list, stage: str) -> dict:
    gaps, samples = prepare(docs, days, votes, stage)
    ref = parent[stage]
    if len(gaps) != 156 or len(samples) != ref["eligible"]:
        raise ValueError("unmatched eligibility")
    keys, base = score(samples, votes, gaps)
    for actual, flag in ((keys, "flip"), (score(samples, votes, [5] * 156)[0], "roll")):
        if actual != {(x["origin"], x["city"]) for x in ref["actions"] if x[flag]}:
            raise ValueError("changed actions")
    for k in ("primary", "external", "joint"):
        prev = ref["reports"][k]["all"]["pairs"]["B"]
        if (
            base[k]["net"] != prev["net"]
            or abs(base[k]["mae_delta_pp"] - prev["mae_delta_pp"]) > 1e-12
        ):
            raise ValueError("score mismatch")
    fixed = {str(i): score(samples, votes, [i] * 156)[1] for i in range(1, 22)}
    moved = {
        str(i): score(samples, votes, [max(0, g - i) for g in gaps])[1]
        for i in (-2, -1, 1, 2)
    }
    rotations = [score(samples, votes, lagged(gaps, i))[1] for i in range(1, 156)]
    overview = {}
    for k, b in base.items():
        good = [v[k] for v in rotations if v[k]["net"] >= b["net"]]
        both = sum(x["mae_delta_pp"] <= b["mae_delta_pp"] for x in good)
        overview[k] = {
            "hit_ties_or_better": len(good),
            "both": both,
            "fixed_range": [
                op(v[k]["net"] for v in fixed.values()) for op in (min, max)
            ],
            "positive_around": all(v[k]["net"] > 0 for v in moved.values()),
        }
    joint = overview["joint"]
    return {
        "gaps": gaps,
        "base": base,
        "fixed": fixed,
        "moved": moved,
        "rotations": rotations,
        "overview": overview,
        "timing_distinct": joint["positive_around"] and 20 * joint["both"] < 155,
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**parent["code_sha256"], **parent["sources"]}.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    docs = [
        json.loads(_verified(OUTPUT_ROOT / k, parent["inputs"][k]))["publication_proxy"]
        for k in (PACE, RANGE, DUAL)
    ]
    days, votes = closes(parent)
    file = "scripts/analysis/run_city_equity_delay.py"
    results = {s: study(parent, docs, days, votes, s) for s in ("initial", "revision")}
    return {
        "kind": "city_equity_delay_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "parent_sha256": PARENT_SHA,
        "code_sha256": {file: sha256((ROOT / file).read_bytes()).hexdigest()},
        "verified_forecast_accuracy": None,
        "historical_vintage_verified": False,
        "passed": parent["passed"]
        and all(v["timing_distinct"] for v in results.values()),
        **results,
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
