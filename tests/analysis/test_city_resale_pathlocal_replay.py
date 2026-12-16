"""Rebuild local features and prove optimality from likelihood score equations."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from math import exp, prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathflow_replay import LAST as FLOW
from tests.analysis.test_city_resale_pathflow_replay import verify_results
from tests.analysis.test_city_resale_pathnews_replay import LAST as NEWS
from tests.analysis.test_city_resale_pathquota_replay import cohorts
from tests.analysis.test_city_resale_pathrank_replay import ORDER
from tests.analysis.test_city_resale_pathrisk_replay import GROUPS, history

LAST = "city-resale-pathlocal-20261216-v1.json"
SHA = "38fbe8872c18157f9220ba79e0ad3dea89ab9d32098c0503177c8839f03622f1"
FILES = (
    "nbs-size-early-20261212-v1.json",
    "nbs-size-201301-201306-v1.json",
    "nbs-size-201912-202610-v1.json",
    "city-size-fill-source-20261212-v1.json",
    "city-transfer-source-20261213-v1.json",
    "city-barometer-source-20261213-v1.json",
    "city-timing-source-20261213-v2.json",
    "city-resistance-source-20261213-v1.json",
    "city-resale-sizesort-source-20261214-v1.json",
)


def sizes(read, dates):
    rows = defaultdict(dict)
    for path in FILES:
        for r in read(path)["sources"]:
            m = ix(r["observation_month"])
            day = r.get("public_by_day")
            if not day:
                dt = datetime.fromisoformat(r["published_at"])
                day = str(dt.astimezone(timezone(timedelta(hours=8))).date())
            assert day == dates[m]
            bands = [r["bands"][k] for k in ("90m2及以下", "90-144m2", "144m2以上")]
            for k in bands[0]:
                assert k not in rows[m]
                if any(b[k] is None for b in bands) or (
                    k == "大理" and m == ix("2017-02")
                ):
                    rows[m][k] = None
                else:
                    rows[m][k] = np.rint([10 * b[k] for b in bands])
    assert len(rows) == 166 and all(len(r) == 68 for r in rows.values())
    return rows


def features(w, states, prices, bands):
    m = ix(w["reference_month"])
    result = {}
    for k, (h, _, old, middle, _) in states.items():
        months = range(m - 2, m + 1)
        total = np.array([prices[t][k] for t in months])
        a = abs(w["cities"][k]["forecast_pct"]["A"])
        z = (total - 1000) * h
        x = [1, a / (a + 2), old != h, middle != h, *(z / (abs(z) + 2))]
        data = np.zeros((3, 4))
        for i, t in enumerate(months):
            v = bands[t][k]
            if v is None:
                data[i, 0] = 1
            else:
                delta = (v - total[i]) * h
                data[i, 1:] = delta / (2 + abs(delta))
        anonymous = data.copy()
        anonymous[:, 1:].sort(axis=1)
        result[k] = {
            "B": x,
            "C": [*x, *anonymous.flat],
            "P": [*x, *data.flat],
            "D": [*x, *data[:, [0, 3, 2, 1]].flat],
        }
    return result


def verify_fit(end, train, fit):
    # The slope penalty plus intercept prior makes the optimum unique.
    ys, weights, vectors = zip(*train[end - 35 : end + 1], strict=True)
    y = np.concatenate(ys)
    w = np.concatenate(weights)
    assert abs(sum(w) - 36) < 1e-10
    for arm in "BCP":
        x = np.vstack([v[arm] for v in vectors])
        beta = np.array(fit[arm])
        prior = beta.copy()
        prior[0] = 1 / (1 + exp(-beta[0])) - 0.5
        residual = y - 1 / (1 + np.exp(-x @ beta))
        np.testing.assert_allclose((w * residual) @ x, prior, atol=2e-10, rtol=0)
    return w @ y / 36


def check(stage, g, z, states, x, labels, dates):
    for name, ids, pool in cohorts(g["groups"]):
        assert not set(pool).intersection(
            ids + g["groups"]["primary"] + g["groups"]["external"]
        )
        train = []
        for i, (w, q) in enumerate(zip(g["windows"], z["forecasts"], strict=True)):
            end = i - 8 - (stage == "initial")
            assert q["origin"] == w["origin"]
            assert q["last"] == (end if end >= 26 else None)
            if i < 26:
                train.append(None)
            else:
                members = [k for k in pool if k in x[i]]
                train.append(
                    (
                        [int(sign(labels[i][k]) == -states[i][k][0]) for k in members],
                        [1 / len(members)] * len(members),
                        {a: [x[i][k][a] for k in members] for a in "BCP"},
                    )
                )
            if end < 61:
                assert not q["rows"] and not q["fits"]
                continue
            assert dates[ix(g["windows"][end]["origin"]) + 6] < w["issued_on"]
            assert x[i].keys() == q["rows"].keys()
            beta = q["fits"][name]
            recent = verify_fit(end, train, beta)
            for k in set(ids).intersection(x[i]):
                scores = {"recent": recent}
                for a in "BCDP":
                    coeff = beta["P" if a == "D" else a]
                    scores[a] = 1 / (1 + exp(-np.dot(x[i][k][a], coeff)))
                row = q["rows"][k]
                np.testing.assert_allclose(
                    row[1:], [scores[a] for a in ORDER], atol=1e-11, rtol=0
                )
                assert row[0] == "".join(
                    a for a in "PBCD" if round(scores[a], 12) > 0.5
                )


def verify_ceiling(g, z, old, new, states, labels):
    for group in (*GROUPS, "external"):
        values = []
        gains = []
        for i, q in enumerate(z["forecasts"]):
            for k in g["groups"][group]:
                if k not in q["rows"]:
                    continue
                f = old[i]["rows"][k]
                n = new[i]["rows"][k]
                assert f[3] == n[3]
                gains.append(-states[i][k][0] * sign(labels[i][k]))
                values.append([f[3], f[-1], n[-1], *q["rows"][k][2:]])
        y = np.array(gains)
        oracle = z["audit"][group]["oracle_only"]
        assert set(oracle) == {s + a for s in ("", "BFN") for a in "bcdp"}
        for arm, proof in oracle.items():
            x = np.array(values)[:, ["BFNdbcp".index(a) for a in arm]]
            used = set()
            for i, j in proof["pairs"]:
                assert 0 <= i < len(y) and 0 <= j < len(y)
                assert (y[i], y[j]) == (1, -1) and np.all(x[i] <= x[j])
                assert not used.intersection((i, j))
                used.update((i, j))
            chosen = np.isin(np.arange(len(y)), proof["selected"])
            assert sum(chosen) == len(proof["selected"])
            for row in x[chosen]:
                assert not np.any(np.all(x[~chosen] >= row, axis=1))
            assert sum(y[chosen]) == proof["max_net"] == gains.count(1) - len(used) // 2


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_local_logit_replay():
    doc = load(LAST, SHA)

    def read(name):
        return load(name, doc["inputs"][name])

    panel, old, new = [
        read(f)["publication_proxy"]
        for f in ("city-resale-dissentrank-20261216-v1.json", FLOW, NEWS)
    ]
    dates, prices = tables(read)
    bands = sizes(read, dates)
    assert doc["score_order"] == ORDER
    for stage, z in doc["publication_proxy"].items():
        g = panel[stage]
        states, _ = history(panel, stage, dates, prices, start=26)
        x, labels = [], []
        for w, state in zip(g["windows"], states, strict=True):
            t = ix(w["origin"])
            x.append(features(w, state, prices, bands))
            labels.append(
                {
                    k: (prod(prices[t + j][k] for j in range(1, 7)) - 10**18) / 10**16
                    for k in w["cities"]
                }
            )
        check(stage, g, z, states, x, labels, dates)
        verify_results(g, z, labels, flow=False)
        verify_ceiling(
            g, z, old[stage]["forecasts"], new[stage]["forecasts"], states, labels
        )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
