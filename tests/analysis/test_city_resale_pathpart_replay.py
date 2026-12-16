"""Reconstruct old calls by month and refit the four market designs as tall matrices."""

from collections import Counter, defaultdict
from math import fsum, prod, sqrt
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathquota_replay import cohorts, verify_interval
from tests.analysis.test_city_resale_pathrank_replay import (
    ORDER,
    cross_sections,
    fit,
    sample,
    verify_scores,
)
from tests.analysis.test_city_resale_pathrisk_replay import GROUPS, history

LAST = "city-resale-pathpart-20261216-v1.json"
SHA = "ee6e43e76b97737571dda4cd1fa787c88d8478dc9ec0e6605ef2cc302f73cbb9"


def extra(w, origins, series, pool):
    dates, prices = series
    m = ix(w["reference_month"])
    data = []
    for k in pool:
        for t in range(m - 5, m):
            old = origins[t]
            assert old["issued_on"] < w["issued_on"]
            f = sign(old["cities"][k]["forecast_pct"]["A"])
            assert all(dates[j] <= w["issued_on"] for j in range(t + 1, m + 1))
            y = sign(prod(prices[j][k] for j in range(t + 1, m + 1)) - 1000 ** (m - t))
            data.append((f, y))
    return {
        h: [
            mean(y == -h for f, y in data),
            mean(f == -h for f, y in data),
            mean(f * y < 0 for f, y in data),
        ]
        for h in (1, -1)
    }


def solve(windows):
    full = np.vstack(windows)
    slopes = {}
    for j, key in enumerate("BCDP", 3):
        x = np.vstack((full[:, :j], np.eye(j)[1:]))
        y = np.concatenate((full[:, -1], np.zeros(j - 1)))
        slopes[key] = np.linalg.lstsq(x, y, rcond=None)[0]
    return slopes


def verify_predictions(stage, g, features, labels, series, z):
    seq = g["windows"]
    origins = {ix(w["origin"]): w for w in seq}
    for name, ids, pool in cohorts(g["groups"]):
        training = []
        design = []
        for i, w in enumerate(seq):
            last = i - 8 - int(stage == "initial")
            anchor = z["forecasts"][i]
            assert anchor["origin"] == w["origin"] and anchor["last"] == (
                last if last >= 26 else None
            )
            if i < 26:
                assert not anchor["rows"] and not anchor["prefix"]
                continue
            prefix = extra(w, origins, series, pool)
            assert anchor["prefix"][name] == prefix[1]
            f = features[i]
            training.append(sample(f, labels[i], pool))
            centers = training[-1][2]
            xs = {h: [*x, *prefix[h]] for h, (x, _) in centers.items()}
            matrix = []
            for other in pool:
                if other in f:
                    side = f[other][0]
                    matrix.append([*xs[side], int(sign(labels[i][other]) * side < 0)])
            design.append(np.array(matrix) / sqrt(len(matrix)))
            if last < 61:
                assert not anchor["rows"]
                continue
            assert series[0][ix(seq[last]["origin"]) + 6] < w["issued_on"]
            stop = last - 25
            recent, _, _, _, rich = fit(training[stop - 36 : stop])
            betas = solve(design[stop - 36 : stop])
            for k in ids:
                row = anchor["rows"].get(k)
                if k not in f:
                    assert row is None
                    continue
                h, _, rank = f[k]
                center = centers[h][1]
                shift = 0.0 if center is None else (rank - center) @ rich
                values = {a: xs[h][: len(b)] @ b + shift for a, b in betas.items()}
                actual = [recent, *[values[a] for a in ORDER[1:]]]
                np.testing.assert_allclose(
                    row[1:], np.clip(actual, 0, 1), rtol=0, atol=1e-11
                )
                assert row[0] == "".join(
                    a for a in "PBCD" if round(float(values[a]), 12) > 0.5
                )


def verify_metrics(g, z, labels, parent):
    scores = defaultdict(list)
    alerts = defaultdict(lambda: defaultdict(list))
    changes = defaultdict(Counter)
    cities = defaultdict(Counter)
    for i, w in enumerate(g["windows"]):
        t = ix(w["origin"])
        outside = not any(
            q // 12 in (2014, 2018, 2021) or ix("2023-05") <= q <= ix("2023-08")
            for q in range(t - 5, t + 6)
        )
        for group in (*GROUPS, "external"):
            if group != "primary" and i < 19:
                continue
            for k in g["groups"][group]:
                row = z["forecasts"][i]["rows"].get(k)
                f = w["cities"][k]["forecast_pct"]["A"]
                y = labels[i][k]
                if row:
                    net = -sign(f) * sign(y)
                    for slot in (
                        ["comparison", "recent_comparison"]
                        if i >= 105
                        else ["comparison"]
                    ):
                        alerts[group, slot][t, sign(f)].append(
                            (*row[1:], net, net == 1)
                        )
                        for arm in "BD":
                            diff = int("P" in row[0]) - int(arm in row[0])
                            if diff:
                                changes[group, slot, arm].update(n=1, net=net * diff)
                                cities[group, slot, arm][k] += net * diff
                for tag, use in (
                    ("all", True),
                    ("recent", i >= 105),
                    ("outside", outside),
                ):
                    if use:
                        for arm in "PBCD":
                            value = -f / 2 if row and arm in row[0] else f
                            scores[group, tag, arm].append(
                                (
                                    sign(value) == sign(y),
                                    bool(sign(value)),
                                    abs(value - y),
                                )
                            )
    for (group, tag, arm), data in scores.items():
        section = z["audit" if tag == "outside" else "results"][group][tag]
        x = section["scores"][arm]
        h, n, e = zip(*data, strict=True)
        assert (len(data), sum(h), sum(n)) == (
            section["n"],
            x["hits"],
            x["directional_n"],
        )
        assert abs(fsum(e) / len(data) - x["mae_pp"]) < 1e-10
    for (group, slot), blocks in alerts.items():
        item = z["audit"][group]
        assert (
            item["start_effect"]
            == z["results"][group]["all"]["scores"]["B"]["hits"]
            - parent["results"][group]["all"]["scores"]["C"]["hits"]
        )
        report = item[slot]
        verify_scores(blocks, report)
        for arm, ref in report["contrast"].items():
            idx = ORDER.index(arm)
            rows = defaultdict(list)
            for (t, _), batch in blocks.items():
                rows[t].extend(
                    (v[idx] - v[-1]) ** 2 - (v[4] - v[-1]) ** 2 for v in batch
                )
            verify_interval(list(rows.values()), ref)
            worst = min(
                mean(x for t, b in rows.items() if t // 12 != yr for x in b)
                for yr in {t // 12 for t in rows}
            )
            assert abs(worst - ref["drop_year"]) < 1e-11
            assert (
                changes[group, slot, arm] == ref["changed"]
                and cities[group, slot, arm] == ref["cities"]
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_rolling_partial_history():
    doc = load(LAST, SHA)

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    parent = read("city-resale-pathquota-20261216-v1.json")["publication_proxy"]
    series = tables(read)
    assert doc["score_order"] == ORDER
    for stage, z in doc["publication_proxy"].items():
        g = panel[stage]
        states, _ = history(panel, stage, *series)
        features, labels = cross_sections(g, states, series[1])
        verify_predictions(stage, g, features, labels, series, z)
        verify_metrics(g, z, labels, parent[stage])
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
