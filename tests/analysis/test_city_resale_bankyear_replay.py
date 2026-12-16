"""Independently reconstruct clocks, endpoint intervals and all issued decisions."""

from datetime import date, timedelta
from fractions import Fraction
from itertools import product
from pathlib import Path

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_shiearly_replay import LAST as PARENT
from tests.analysis.test_city_resale_shiearly_replay import SHA as PARENT_SHA

LAST = "city-resale-bankyear-20261216-v1.json"
SHA = "ca550048fdd3f2048e8e1e4de89c17536d0e914f119a0dc325085002464ac14b"
FILES = {
    "北京": "beijing-pbc-household-20261213-v1.json",
    "厦门": "xiamen-pbc-household-20261213-v2.json",
    "武汉": "city-resale-localbank-source-20261214-v2.json",
}


def clocks(doc):
    banks = {}
    for k, name in FILES.items():
        rows = load(name, doc["inputs"][name])["sources"]
        series = banks[k] = {}
        for r in rows:
            m = r["observation_month"]
            public = r["published_at"][:10]
            if k == "武汉":
                if m in ("2020-02", "2020-03"):
                    continue
                number = r["loan_hundredths_yi"]
                bound = max(
                    date.fromisoformat(r["image_url"].split("/W0")[1][:8]),
                    date.fromisoformat(r["source_url"].split("/t")[-1][:8]),
                )
                assert str(max(date.fromisoformat(public), bound)) == r["public_by"]
            else:
                number = r["rmb_long_hundredths_yi"]
                stem = Path(r["attachment_url"]).stem
                bound = (
                    date.fromisoformat(stem[:8])
                    if stem.isdecimal()
                    else date.fromisoformat(public)
                )
            series[ix(m)] = (max(date.fromisoformat(public), bound), number, m)
    return banks


def constant(values):
    return int(min(values) > 0) - int(max(values) < 0)


def assess(k, series, when, lag, h):
    valid = {
        j: v
        for j, v in series.items()
        if v[0] < date.fromisoformat(when) - timedelta(days=lag)
    }
    if not valid:
        return {"actions": "", "state": "unavailable"}
    end = max(valid)
    q = {"actions": "", "month": valid[end][2], "state": "stale"}
    if end < ix(when) - 2:
        return q
    q["state"] = "current"
    cuts = ["2015-01", "2023-01", "2025-01"] + (["2026-03"] if k == "北京" else [])
    for name, lags in [("quarter", [0, 3, 12, 15]), ("annual", [0, 12, 24])]:
        if any(end - lags[-1] < ix(c) <= end for c in cuts):
            q[name] = {"state": "break"}
            continue
        if not all(end - i in valid for i in lags):
            q[name] = {"state": "missing"}
            continue
        dates, nums, months = zip(*(valid[end - j] for j in lags), strict=True)
        combos = list(product(*[(2 * x - 1, 2 * x + 1) for x in nums]))
        if name == "quarter":
            votes = [constant([a - b - c + d for a, b, c, d in combos])]
            if votes[0] == -h:
                q["actions"] = "D"
        else:
            rate = constant([Fraction(x, y) - Fraction(y, z) for x, y, z in combos])
            amount = constant([x - y - (y - z) for x, y, z in combos])
            votes = [rate, amount]
            q["actions"] = {
                (True, True): "PBC",
                (True, False): "B",
                (False, True): "C",
                (False, False): "",
            }[rate == -h, amount == -h] + q["actions"]
        q[name] = {
            "state": "ready",
            "votes": votes,
            "values": list(nums),
            "latest": str(max(dates) + timedelta(days=lag)),
            "suspect": k == "武汉" and any("2021-04" <= m <= "2021-08" for m in months),
        }
    return q


def verify_availability(z, g, labels, moves):
    for group, signal in z["signal"].items():
        for k, r in signal.get("cities", {}).items():
            for term in ("annual", "quarter"):
                by_state = {}
                for w in g["windows"][0 if group == "primary" else 19 :]:
                    t = w["origin"]
                    if k not in moves.get(t, {}):
                        continue
                    info = moves[t][k]
                    key = info.get(term, info)["state"]
                    value = labels[t, k] * w["cities"][k]["forecast_pct"]["A"]
                    by_state.setdefault(key, [0, 0, 0])[
                        0 if value < 0 else 1 if value > 0 else 2
                    ] += 1
                assert r[term] == by_state


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_annual():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    banks = clocks(doc)
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for lag, report in [(0, z), (7, z["delayed"])]:
            moves = {}
            for w in g["windows"]:
                t = w["origin"]
                m = max(q for q, d in dates.items() if d <= w["issued_on"])
                for k, series in banks.items():
                    if k not in w["cities"]:
                        continue
                    f = w["cities"][k]["forecast_pct"]["A"]
                    if f * (prices[m][k] - 1000) > 0:
                        moves.setdefault(t, {})[k] = assess(
                            k, series, w["issued_on"], lag, 1 if f > 0 else -1
                        )
            assert moves == report["rows"]
            verify_stats(report, g, labels, moves)
            verify_availability(report, g, labels, moves)
            if not lag:
                verify_loss(z, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
