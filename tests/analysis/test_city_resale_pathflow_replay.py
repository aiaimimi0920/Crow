"""Reprice each report from source rows; solve on tall, unaggregated donor matrices."""

from collections import Counter, defaultdict
from math import fsum, sqrt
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

LAST = "city-resale-pathflow-20261216-v1.json"
SHA = "04f09095fdd97aa04f4ce59fadc76b434ad546ad3fa51e3c5b15be3641e9aa26"
DELAYS = ["lag_sales", "lag_credit", "lag_both"]


def economic(w, sources, doc):
    rows, loans = sources
    day = w["issued_on"]
    t = ix(w["origin"])
    visible = {m: r for m, r in rows.items() if r["public_by_day"] < day}
    m = max(visible)
    a = None
    if m >= t - 2:
        assert ix(doc["sales"]["month"]) == m
        if m % 12 and m - 1 in visible:
            data = [
                [visible[j][key + "_yoy_tenths"] for j in (m, m - 1)]
                for key in ("residential", "deposit", "mortgage")
            ]
            if all(None not in pair for pair in data):
                votes = [sign(x - y) if abs(x - y) > 1 else 0 for x, y in data]
                assert votes == doc["sales"]["votes"]
                a = mean(votes)
    public = {q: r for q, r in loans.items() if r["published_at"][:10] < day}
    end = max(public)
    c = doc["credit"]
    assert ix(c["month"]) == end and c["visible_on"] < day

    def cumulative(q):
        while True:
            v = public[q]["flows"]
            if "ytd" in v:
                yield q, "ytd"
                return
            yield q, "monthly"
            if q % 12 == 0:
                return
            q -= 1

    def quarter(q):
        parts = Counter(cumulative(q))
        if q % 12 != 2:
            parts.subtract(cumulative(q - 3))
        if q % 12 < 2:
            parts.update(cumulative(q - q % 12 - 1))
        return parts

    b = None
    if end < t - 2:
        assert c["state"] == "stale"
    elif any(end - 14 < j <= end for j in [ix("2015-01"), ix("2023-01")]):
        assert c["state"] == "scope_break"
    else:
        weights = quarter(end)
        weights.subtract(quarter(end - 12))
        if any(kind not in public[j]["flows"] for j, kind in weights):
            assert c["state"] == "incomplete"
        else:
            terms = [(n, public[j]["flows"][kind]) for (j, kind), n in weights.items()]
            change = sum(n * v["flow_yi"] for n, v in terms)
            radius = sum(abs(n) * v["tick_yi"] for n, v in terms) / 2
            assert (change, radius) == (c["delta_yi"], c["radius_yi"])
            b = sign(change) if abs(change) > radius else 0
    assert (a, b) == (doc["sales"]["value"], c["value"])
    return a, b


def verify_models(g, features, labels, stage, z, sources, dates):
    seq = g["windows"]
    forecasts = z["forecasts"]
    values = [
        economic(w, sources, row["report"]) if i >= 25 else None
        for i, (w, row) in enumerate(zip(seq, forecasts, strict=True))
    ]
    for _, ids, pool in cohorts(g["groups"]):
        train = []
        design = []
        for i, w in enumerate(seq):
            end = i - 8 - int(stage == "initial")
            anchor = forecasts[i]
            assert anchor["origin"] == w["origin"] and anchor["last"] == (
                end if end >= 26 else None
            )
            if i < 26:
                assert not anchor["rows"]
                continue
            f = features[i]
            train.append(sample(f, labels[i], pool))
            centers = train[-1][2]

            def vector(h, a, b, centers=centers):
                return [
                    *centers[h][0],
                    int(a is not None),
                    int(b is not None),
                    -h * (a or 0) / 2,
                    -h * (b or 0) / 2,
                ]

            rows = []
            for k in pool:
                if k in f:
                    side = f[k][0]
                    rows.append(
                        [*vector(side, *values[i]), int(side * sign(labels[i][k]) < 0)]
                    )
            design.append(np.array(rows) / sqrt(len(rows)))
            if end < 61:
                assert not anchor["rows"]
                continue
            assert dates[ix(seq[end]["origin"]) + 6] < w["issued_on"]
            stop = end - 25
            recent, _, _, _, rich = fit(train[stop - 36 : stop])
            matrix = np.vstack(design[stop - 36 : stop])
            beta = {}
            for arm, j in zip("BCDP", (3, 5, 6, 7), strict=True):
                x = np.vstack((matrix[:, :j], np.eye(j)[1:]))
                y = np.r_[matrix[:, -1], np.zeros(j - 1)]
                beta[arm] = np.linalg.lstsq(x, y, rcond=None)[0]
            for k in ids:
                row = anchor["rows"].get(k)
                if k not in f:
                    assert row is None
                    continue
                h, _, rank = f[k]
                center = centers[h][1]
                shift = 0.0 if center is None else (rank - center) @ rich
                a, b = values[i]
                u, v = values[i - 1]
                full = vector(h, a, b)
                p = {
                    arm: full[: len(coeff)] @ coeff + shift
                    for arm, coeff in beta.items()
                }
                tests = [
                    vector(h, *pair) @ beta["P"] + shift
                    for pair in [(u, b), (a, v), (u, v)]
                ]
                expected = [recent, *[p[arm] for arm in ORDER[1:]], *tests]
                np.testing.assert_allclose(
                    row[1:] + anchor["delays"][k],
                    np.clip(expected, 0, 1),
                    rtol=0,
                    atol=1e-11,
                )
                assert row[0] == "".join(
                    a for a in "PBCD" if round(float(p[a]), 12) > 0.5
                )


def verify_results(g, z, labels, *, flow=True):
    stats = defaultdict(list)
    alerts = defaultdict(lambda: defaultdict(list))
    masks = defaultdict(list)
    differences = defaultdict(lambda: defaultdict(list))
    for i, w in enumerate(g["windows"]):
        t = ix(w["origin"])
        q = z["forecasts"][i]
        outside = not any(
            j // 12 in (2014, 2018, 2021) or ix("2023-05") <= j <= ix("2023-08")
            for j in range(t - 5, t + 6)
        )
        for group in (*GROUPS, "external"):
            if group != "primary" and i < 19:
                continue
            for k in g["groups"][group]:
                row = q["rows"].get(k)
                f = w["cities"][k]["forecast_pct"]["A"]
                y = labels[i][k]
                if row:
                    net = -sign(f) * sign(y)
                    vals = dict(zip(ORDER, row[1:], strict=True))
                    if flow:
                        mask = "".join(
                            str(int(q["report"][key]["value"] is not None))
                            for key in ("sales", "credit")
                        )
                        vals.update(zip(DELAYS, q["delays"][k], strict=True))
                    for slot in (
                        ["comparison", "recent_comparison"]
                        if i >= 105
                        else ["comparison"]
                    ):
                        alerts[group, slot][t, sign(f)].append(
                            (*row[1:], net, net == 1)
                        )
                        if flow:
                            masks[group, slot, mask].append((t, net, vals))
                        for arm in ["B", "C", "D"] + (DELAYS if flow else []):
                            differences[group, slot, arm][t].append(
                                (vals[arm] - int(net == 1)) ** 2
                                - (vals["P"] - int(net == 1)) ** 2
                            )
                for tag, use in (
                    ("all", True),
                    ("recent", i >= 105),
                    ("outside", outside),
                ):
                    if use:
                        for arm in "PBCD":
                            value = -f / 2 if row and arm in row[0] else f
                            stats[group, tag, arm].append(
                                (
                                    sign(value) == sign(y),
                                    bool(sign(value)),
                                    abs(value - y),
                                )
                            )
    for (group, tag, arm), data in stats.items():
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
        verify_scores(blocks, z["audit"][group][slot])
    for (group, slot, mask), batch in masks.items():
        ref = z["audit"][group][slot]["masks"][mask]
        assert ref["months"] == len({r[0] for r in batch}) and ref["n"] == len(batch)
        for arm, v in ref["arms"].items():
            net = [y for _, y, p in batch if p[arm] > 0.5]
            assert (len(net), sum(net)) == (v["actions"], v["net"])
            assert (
                abs(mean((p[arm] - int(y == 1)) ** 2 for _, y, p in batch) - v["brier"])
                < 1e-11
            )
    for (group, slot, arm), months in differences.items():
        verify_interval(list(months.values()), z["audit"][group][slot]["contrast"][arm])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_release_replay():
    doc = load(LAST, SHA)

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    series = tables(read)
    sources = [
        {
            ix(r["observation_month"]): r
            for r in read(k)["sources"]
            if r["observation_month"] >= "2012-01"
        }
        for k in (
            "city-resale-pipeline-source-20261214-v1.json",
            "pbc-household-20261212-v1.json",
        )
    ]
    assert (doc["score_order"], doc["delay_order"]) == (ORDER, DELAYS)
    for stage, z in doc["publication_proxy"].items():
        g = panel[stage]
        states, _ = history(panel, stage, *series)
        features, labels = cross_sections(g, states, series[1])
        verify_models(g, features, labels, stage, z, sources, series[0])
        verify_results(g, z, labels)
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
