"""Verify whole-cohort removal and prefix gains from direct order statistics."""

from collections import Counter, defaultdict
from math import fsum
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathrank_replay import (
    ORDER,
    cross_sections,
    fit,
    sample,
    verify_scores,
)
from tests.analysis.test_city_resale_pathrisk_replay import GROUPS, history

LAST = "city-resale-pathquota-20261216-v1.json"
SHA = "da5ca4838a637d2ed7e59b001ddbc94ed7512a7745c6806d119609a45ed9ca45"


def cohorts(groups):
    yield "protected", groups["primary"] + groups["external"], groups["donors"]
    for group, tag, n in (("donors", "donor", 3), ("market16", "other", 2)):
        names = sorted(groups[group])
        for j in range(n):
            ids = [k for i, k in enumerate(names) if i % n == j]
            yield tag + str(j), ids, [k for k in names if k not in ids]


def prefix(cells, net, stats):
    if not cells:
        return None
    traces = []
    for a, b, key in ((3, 4, "B"), (4, 3, "C")):
        ids = sorted(cells, key=lambda k: (-cells[k][a], -cells[k][b], k))
        allocated = 2 if key == "B" else 5
        assert [cells[k][allocated] for k in ids] == sorted(
            (row[b] for row in cells.values()), reverse=True
        )
        values = [net[k] for k in ids]
        stats[key + "_ceiling"] += max(sum(values[:j]) for j in range(len(values) + 1))
        traces.append([values[:j].count(1) for j in range(1, len(ids))])
    for a, b, name in ((5, 3, "PB"), (4, 2, "CD")):
        for tag in ("flip", "alert"):
            field = name + "_" + tag

            def choose(v, mode=tag):
                return int(v > 0.5 if mode == "flip" else v >= 1 / 3)

            for k, row in cells.items():
                diff = choose(row[a]) - choose(row[b])
                stats[field + "_n"] += choose(row[a])
                stats[field + "_swaps"] += int(diff > 0)
                if tag == "flip":
                    stats[field + "_net_delta"] += diff * net[k]
                else:
                    stats[field + "_fp_delta"] += diff * int(net[k] != 1)
    if len(cells) == 1:
        stats["single"] += 1
        return None
    before, after = traces
    change = mean(after) - mean(before)
    stats["blocks"] += 1
    stats["all_equal"] += int(before == after)
    stats["win" if change > 0 else "loss" if change < 0 else "tie"] += 1
    return change


def verify_interval(rows, doc):
    size = len(rows)
    rng = np.random.default_rng(20261216)
    indices = rng.integers(size, size=(4000, (size + 11) // 12))
    data = np.array([(sum(r), len(r)) for r in rows] * 2)
    cumulative = np.vstack(([0, 0], np.cumsum(data, axis=0)))
    sums = np.zeros((4000, 2))
    for j, left in enumerate(indices.T):
        length = min(size - 12 * j, 12)
        sums += cumulative[left + length] - cumulative[left]
    np.testing.assert_allclose(
        doc["interval"], np.percentile(sums[:, 0] / sums[:, 1], [2.5, 97.5]), atol=1e-12
    )
    assert abs(mean(x for row in rows for x in row) - doc["mean"]) < 1e-12


def check(stage, panel, z, series):
    dates, prices = series
    g = panel[stage]
    groups = g["groups"]
    states, _ = history(panel, stage, dates, prices)
    features, labels = cross_sections(g, states, prices)
    forecasts = z["forecasts"]
    combined = defaultdict(lambda: defaultdict(list))
    for name, ids, pool in cohorts(groups):
        assert not set(pool).intersection(ids + groups["primary"] + groups["external"])
        train = [
            sample(f, y, pool) if f else None
            for f, y in zip(features, labels, strict=True)
        ]
        stats = defaultdict(Counter)
        months = defaultdict(list)
        for i, w in enumerate(g["windows"]):
            end = i - 8 - int(stage == "initial")
            anchor = forecasts[i]
            assert anchor["origin"] == w["origin"] and anchor["last"] == (
                end if end >= 20 else None
            )
            if end < 55:
                assert not anchor["rows"]
                continue
            assert dates[ix(g["windows"][end]["origin"]) + 6] < w["issued_on"]
            recent, market, base, _, rich = fit(train[end - 35 : end + 1])
            cells = defaultdict(dict)
            net = {}
            for k in ids:
                v = anchor["rows"].get(k)
                if k not in features[i]:
                    assert v is None
                    continue
                h, _, rank = features[i][k]
                x, center = train[i][2][h]
                u = rank - center if center is not None else np.zeros(3)
                raw = x @ market
                np.testing.assert_allclose(
                    [v[1], v[4], v[3]],
                    np.clip([recent, raw + u @ rich, raw + u @ base], 0, 1),
                    rtol=0,
                    atol=1e-11,
                )
                assert v[0] == "".join(a for a in "PBCD" if v[1 + ORDER.index(a)] > 0.5)
                cells[h][k] = v
                net[k] = -h * sign(labels[i][k])
            for tag in ["quota", "recent_quota"] if i >= 105 else ["quota"]:
                r = [prefix(cells[h], net, stats[tag]) for h in (-1, 1)]
                months[tag].append([x for x in r if x is not None])
                combined[tag][i].extend(months[tag][-1])
        for tag, rows in months.items():
            ref = z[tag]["by_fold"][name]
            assert ref["stats"] == stats[tag]
            for a, b in zip(rows, ref["months"], strict=True):
                np.testing.assert_allclose(a, b, atol=1e-12)
            verify_interval(rows, ref)
    for tag, months in combined.items():
        verify_interval(list(months.values()), z[tag])
    stats = defaultdict(list)
    alerts = defaultdict(lambda: defaultdict(list))
    for i, w in enumerate(g["windows"]):
        t = ix(w["origin"])
        outside = not any(
            q // 12 in (2014, 2018, 2021) or ix("2023-05") <= q <= ix("2023-08")
            for q in range(t - 5, t + 6)
        )
        for group in (*GROUPS, "external"):
            if group != "primary" and i < 19:
                continue
            for k in groups[group]:
                row = forecasts[i]["rows"].get(k)
                f = w["cities"][k]["forecast_pct"]["A"]
                y = labels[i][k]
                if row:
                    gain = -sign(f) * sign(y)
                    for slot in (
                        ["comparison", "recent_comparison"]
                        if i >= 105
                        else ["comparison"]
                    ):
                        alerts[group, slot][t, sign(f)].append(
                            (*row[1:], gain, gain == 1)
                        )
                for tag, use in (
                    ("all", True),
                    ("recent", i >= 105),
                    ("outside", outside),
                ):
                    if use:
                        for arm in "PBCD":
                            v = -f / 2 if row and arm in row[0] else f
                            stats[group, tag, arm].append(
                                (sign(v) == sign(y), bool(sign(v)), abs(v - y))
                            )
    for (group, slot), blocks in alerts.items():
        verify_scores(blocks, z["audit"][group][slot])
    for (group, tag, arm), rows in stats.items():
        section = z["audit" if tag == "outside" else "results"][group][tag]
        x = section["scores"][arm]
        h, n, e = zip(*rows, strict=True)
        assert (len(rows), sum(h), sum(n)) == (
            section["n"],
            x["hits"],
            x["directional_n"],
        )
        assert abs(fsum(e) / len(rows) - x["mae_pp"]) < 1e-10


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_block_holdouts_and_permutations():
    doc = load(LAST, SHA)

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    series = tables(read)
    assert doc["score_order"] == ORDER
    for stage, z in doc["publication_proxy"].items():
        check(stage, panel, z, series)
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
