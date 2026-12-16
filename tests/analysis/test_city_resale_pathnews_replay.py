"""Rebuild 35 adjacent changes from index slices and solve tall donor systems."""

from collections import defaultdict
from math import sqrt

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathflow_replay import LAST as FLOW
from tests.analysis.test_city_resale_pathflow_replay import SHA as FLOW_SHA
from tests.analysis.test_city_resale_pathflow_replay import verify_results
from tests.analysis.test_city_resale_pathquota_replay import cohorts
from tests.analysis.test_city_resale_pathrank_replay import ORDER, cross_sections
from tests.analysis.test_city_resale_pathrisk_replay import GROUPS, history

LAST = "city-resale-pathnews-20261216-v1.json"
SHA = "e9304e1bec8b4b77b60b981e1c51e90995a1e210fdaab75b3053e18efddfa4e3"


def changes(parent, seq):
    diffs = {}
    for i in range(26, len(seq)):
        delta = []
        for key in ("sales", "credit"):
            a, b = [v["report"][key] for v in parent[i - 1 : i + 1]]
            for r, w in zip((a, b), seq[i - 1 : i + 1], strict=True):
                if r["value"] is not None:
                    assert (
                        r["public" if key == "sales" else "visible_on"] < w["issued_on"]
                    )
            x, y = a["value"], b["value"]
            if None in (x, y) or ix(b["month"]) == ix(a["month"]):
                delta.append(0)
            else:
                assert ix(b["month"]) > ix(a["month"])
                delta.append((y - x) / 2)
        diffs[i] = np.array(delta)
    return diffs


def solve(pool, features, labels, diff, end):
    design = [np.column_stack((np.eye(3), np.zeros(3)))]
    for j in range(end - 34, end + 1):
        batch = []
        for k in pool:
            if k not in features[j] or k not in features[j - 1]:
                continue
            a, b = features[j - 1][k], features[j][k]
            h = a[0]
            if b[0] != h:
                continue
            y = [int(sign(labels[q][k]) == -h) for q in (j - 1, j)]
            x = int(b[1] == h) - int(a[1] == h)
            batch.append([x, *(-h * diff[j]), y[1] - y[0]])
        if batch:
            design.append(np.array(batch) / sqrt(len(batch)))
    rows = np.vstack(design)
    return np.linalg.lstsq(rows[:, :3], rows[:, 3], rcond=None)[0]


def verify(g, z, parent, stage, features, labels, dates):
    seq = g["windows"]
    diff = changes(parent, seq)
    for i, (w, q, ref) in enumerate(zip(seq, z["forecasts"], parent, strict=True)):
        last = i - 8 - int(stage == "initial")
        assert q["origin"] == w["origin"] == ref["origin"]
        assert q["last"] == (last if last >= 26 else None)
        assert q["rows"].keys() == ref["rows"].keys()
        if i >= 26:
            np.testing.assert_array_equal(q["news"], diff[i])
        if last < 61:
            assert not q["fits"] and not q["rows"]
            continue
        assert dates[ix(seq[last]["origin"]) + 6] < w["issued_on"]
        assert features[i].keys() == q["rows"].keys()
        for name, ids, pool in cohorts(g["groups"]):
            assert not set(pool).intersection(ids)
            beta = solve(pool, features, labels, diff, last)
            np.testing.assert_allclose(q["fits"][name], beta, atol=1e-12, rtol=0)
            for k in ids:
                if k not in features[i]:
                    continue
                h = features[i][k][0]
                same = k in features[i - 1] and features[i - 1][k][0] == h
                x, y = -h * beta[1:] * diff[i] * int(same)
                base = ref["rows"][k]
                b = base[3]
                row = q["rows"][k]
                expected = np.clip([base[1], b + y, b, b + x, b + x + y], 0, 1)
                np.testing.assert_allclose(row[1:], expected, atol=1e-11, rtol=0)
                assert row[0] == "".join(
                    a
                    for a in "PBCD"
                    if round(float(expected[ORDER.index(a)]), 12) > 0.5
                )
                if not same or not diff[i].any():
                    assert row[2:] == [b] * 4


def verify_decisions(g, z, parent, labels):
    for group in (*GROUPS, "external"):
        counts = defaultdict(list)
        for i, q in enumerate(z["forecasts"]):
            for k in set(g["groups"][group]).intersection(q["rows"]):
                call = g["windows"][i]["cities"][k]["forecast_pct"]["A"]
                gain = -sign(call) * sign(labels[i][k])
                if parent[i]["rows"][k][-1] > 0.5:
                    pair = [
                        r["report"]["credit"]["value"] for r in parent[i - 1 : i + 1]
                    ]
                    same = pair in ([1, 1], [-1, -1])
                    counts["repeat" if same else "other"].append(gain)
                row = q["rows"][k]
                action = int(row[-1] > 0.5) - int(row[3] > 0.5)
                if action:
                    counts["added" if action > 0 else "removed"].append(gain * action)
        audit = z["audit"][group]
        for name in ("repeat", "other", "added", "removed"):
            assert audit["decisions"][name] == {
                "n": len(counts[name]),
                "net": sum(counts[name]),
            }
        assert audit["P"]["net"] - audit["B"]["net"] == sum(
            counts["added"] + counts["removed"]
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_paired_changes():
    doc = load(LAST, SHA)
    assert doc["inputs"][FLOW] == FLOW_SHA and doc["score_order"] == ORDER

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(FLOW)["publication_proxy"]
    series = tables(read)
    for stage, z in doc["publication_proxy"].items():
        g = panel[stage]
        ref = prior[stage]["forecasts"]
        states, _ = history(panel, stage, *series)
        features, labels = cross_sections(g, states, series[1])
        verify(g, z, ref, stage, features, labels, series[0])
        verify_decisions(g, z, ref, labels)
        verify_results(g, z, labels, flow=False)
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
