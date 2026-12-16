"""Recheck the symmetric decomposition and circular resamples by block totals."""

from math import ceil, fsum, prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathomit_replay import LAST as PARENT
from tests.analysis.test_city_resale_pathomit_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathquota_replay import cohorts
from tests.analysis.test_city_resale_pathrange_replay import LAST as RANGE
from tests.analysis.test_city_resale_pathsplit_replay import LAST as SPLIT
from tests.analysis.test_city_resale_pathsplit_replay import features, scores
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-pathmix-20261216-v1.json"
SHA = "f5196bc699f40d8b7d76537519ad33befc8b62950d26cf1da59b662e30f95c23"


def verify_interval(months, w, ref):
    n = len(months)
    starts = np.random.default_rng(20261216).integers(n, size=(4000, ceil(n / w)))
    matrix = np.array([[fsum(v), len(v)] for v in months] * 2)
    result = np.zeros((4000, 2))
    for j, col in enumerate(starts.T):
        width = min(n - j * w, w)
        totals = np.array([matrix[i : i + width].sum(0) for i in range(n)])
        result += totals[col]
    nonempty = result[result[:, 1] > 0]
    assert ref["empty"] == 4000 - len(nonempty)
    values = np.sort(nonempty[:, 0] / nonempty[:, 1])
    for t, bound in zip((0.025, 0.975), ref["bounds"], strict=True):
        assert (
            abs(
                bound - np.interp(t * (len(values) - 1), np.arange(len(values)), values)
            )
            < 1e-12
        )


def verify_audit(seq, labels, keys, z, ref):
    for arm in "PBCD":
        base = []
        calendar = []
        inside = []
        by_year = []
        clips = 0
        for w in seq[19:]:
            t = w["origin"]
            differences = []
            for k, r in z["rows"].get(t, {}).items():
                if k not in keys or arm not in r["scores"]:
                    continue
                y = int(sign(labels[t, k]) < 0)
                loss = (y - r["scores"]["d"]) ** 2
                diff = loss - (y - r["scores"][arm]) ** 2
                base.append(loss)
                differences.append(diff)
                by_year.append((t[:4], diff))
                if r["state"] == "in":
                    inside.append(diff)
                clips += arm == "D" and r["clipped"]
            calendar.append(differences)
        item = ref[arm]
        assert item["clipped"] == clips and item["n"] == len(base)
        assert abs(item["d"] - np.mean(base)) < 1e-12
        assert abs(item["gain"] - np.mean([v for _, v in by_year])) < 1e-12
        assert abs(item["inside"] - np.mean(inside)) < 1e-12
        low = min(
            np.mean([v for j, v in by_year if j != yr])
            for yr in {y for y, _ in by_year}
        )
        assert abs(item["drop_year"] - low) < 1e-12
        for width in (12, 24):
            verify_interval(calendar, width, item["interval"][str(width)])


def verify(g, z, prior, limits, prices):
    seq = g["windows"]
    labels = {
        (w["origin"], k): (
            prod(prices[ix(w["origin"]) + j][k] for j in range(1, 7)) - 10**18
        )
        / 10**16
        for w in seq
        for k in w["cities"]
    }
    for i, (w, old) in enumerate(zip(seq, prior, strict=True)):
        t = w["origin"]
        assert old["origin"] == t
        assert old["rows"].keys() == z["rows"].get(t, {}).keys()
        for name, ids, pool in cohorts(g["groups"]):
            if name not in old["fits"]:
                continue
            model = old["fits"][name]
            counts = []
            for j in range(old["last"] - 35, old["last"] + 1):
                prev = seq[j]
                up = [
                    k for k in pool if sign(prev["cities"][k]["forecast_pct"]["A"]) > 0
                ]
                u = len(up)
                if u >= 2:
                    f = sum(sign(labels[prev["origin"], k]) < 0 for k in up)
                    counts.append(
                        [
                            f / u,
                            2 * f * (u - f) / (u * (u - 1)),
                            f * (f - 1) / (u * (u - 1)),
                        ]
                    )
            d, q0, both = np.mean(counts, axis=0)
            assert abs(d - both - q0 / 2) < 1e-12
            x = features(i, seq, prices, pool, ids)
            for k in set(ids).intersection(old["rows"]):
                v = scores(model, x[k][0])
                q, b, c = [v[a] for a in "qbc"]
                raw = d + q * c - q / 2
                expected = {
                    "d": d,
                    "P": both + q0 * c,
                    "C": b + q0 * (c - b),
                    "D": np.clip(raw, 0, 1),
                }
                if q0 < 1:
                    expected["B"] = both * (1 - q) / (1 - q0) + q * c
                row = z["rows"][t][k]
                assert row["state"] == limits[i][name]["state"]
                assert row["clipped"] == (not 0 <= raw <= 1)
                assert expected.keys() == row["scores"].keys()
                assert all(
                    abs(p - row["scores"][a]) < 6e-13 for a, p in expected.items()
                )
                assert row["actions"] == "".join(
                    a for a in "PBCD" if round(expected.get(a, 0), 12) > 0.5
                )
    verify_stats(z, g, labels, z["rows"])
    for name, ref in z["risk"].items():
        verify_audit(seq, labels, g["groups"][name], z, ref)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_mix_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    _, prices = tables(read)
    split = read(SPLIT)["publication_proxy"]
    limits = read(RANGE)["publication_proxy"]
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for stage, g in panel.items():
        verify(
            g,
            doc["publication_proxy"][stage],
            split[stage]["forecasts"],
            limits[stage]["limits"],
            prices,
        )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
