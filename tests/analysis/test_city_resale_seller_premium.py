"""Paired attribution: how much of the apparent gain is merely shrinking A?"""

from math import fsum
from random import Random

import pytest

from tests.analysis.test_city_resale_sellonce_replay import LAST as LIMITED
from tests.analysis.test_city_resale_sellonce_replay import SHA as LIMITED_SHA
from tests.analysis.test_city_resale_selltape_replay import LAST as NEWS
from tests.analysis.test_city_resale_selltape_replay import ROOT, load
from tests.analysis.test_city_resale_selltape_replay import SHA as NEWS_SHA


def interval(deltas, width):
    rng = Random(20261216)
    n = len(deltas)
    double = deltas + deltas
    draws = []
    for _ in range(10000):
        sample = []
        while len(sample) < n:
            start = rng.randrange(n)
            sample.extend(double[start : start + width])
        hits, errors = zip(*sample[:n], strict=True)
        draws.append((sum(hits) / 7, fsum(errors) / 700))
    return [
        (round(v[249], 5), round(v[9749], 5))
        for v in map(sorted, zip(*draws, strict=True))
    ]


def paired(panel, signals, stage):
    paths = {a: [] for a in ("flip", "shrink", "zero", "premium")}
    for w in panel[stage]["windows"]:
        t = w["origin"]
        record = signals.get(t, {}).get("rows", {}).get("北京")
        c = w["cities"]["北京"]
        f, y = c["forecast_pct"]["A"], c["observed_pct"]
        activated = record and record["signals"][0] * f < 0
        for arm, call, base in (
            ("flip", -f / 2, f),
            ("shrink", f / 2, f),
            ("zero", 0, f),
            ("premium", -f / 2, f / 2),
        ):
            value = (
                (int(call * y > 0) - int(base * y > 0), abs(call - y) - abs(base - y))
                if activated
                else (0, 0)
            )
            paths[arm].append(value)
    return paths


@pytest.mark.parametrize(
    "name,digest,stage,savings,bands",
    [
        (
            NEWS,
            NEWS_SHA,
            "initial",
            [-0.024391, -0.017122, -0.027729, -0.007270],
            [(-0.02239, 0.00823), (-0.02254, 0.00740)],
        ),
        (
            NEWS,
            NEWS_SHA,
            "revision",
            [-0.028081, -0.016250, -0.025986, -0.011831],
            [(-0.02944, 0.00448), (-0.02836, 0.00271)],
        ),
        (
            LIMITED,
            LIMITED_SHA,
            "initial",
            [-0.013898, -0.015397, -0.021816, 0.001499],
            [(-0.01449, 0.01948), (-0.01466, 0.01869)],
        ),
        (
            LIMITED,
            LIMITED_SHA,
            "revision",
            [-0.010031, -0.012854, -0.015463, 0.002823],
            [(-0.01438, 0.02183), (-0.01488, 0.02080)],
        ),
    ],
)
def test_sign_premium(name, digest, stage, savings, bands):
    if not (ROOT / name).exists():
        pytest.skip("requires sealed receipts")
    d = load(name, digest)
    key = "city-resale-dissentrank-20261216-v1.json"
    panel = load(key, d["inputs"][key])["publication_proxy"]
    primary = set(panel[stage]["groups"]["primary"])
    assert len(primary) == 4 and len(panel[stage]["windows"]) == 175
    assert all(
        not (set(row["rows"]) & primary - {"北京"}) for row in d["signals"].values()
    )
    paths = paired(panel, d["signals"], stage)
    assert [
        round(fsum(x for _, x in seq) / 700, 6) for seq in paths.values()
    ] == savings
    results = d["publication_proxy"][stage]["results"]["primary"]["all"]["scores"]
    assert (
        sum(h for h, _ in paths["flip"]) == results["P"]["hits"] - results["A"]["hits"]
    )
    assert round(results["P"]["mae_pp"] - results["A"]["mae_pp"], 6) == savings[0]
    for width, expected in zip([12, 24], bands, strict=True):
        hits, err = interval(paths["premium"], width)
        assert err == expected and hits[0] < 0 < hits[1]
        _, overall = interval(paths["flip"], width)
        assert (overall[1] < 0) == (name == NEWS)
