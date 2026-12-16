"""Replay soft weighting from price ticks with a rank-count tie implementation."""

from itertools import combinations
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathmix_replay import LAST as PARENT
from tests.analysis.test_city_resale_pathmix_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathmix_replay import verify_interval
from tests.analysis.test_city_resale_pathquota_replay import cohorts

LAST = "city-resale-pathsize-20261216-v1.json"
SHA = "214e82eba3b0e1c49ab5911d710ed3f0c5d88ef6301cc2d9d83d16b7562b10ec"


def verify(seq, ids, fold, raw, stats, prices):
    losses = []
    rankings = []
    timeline = []
    for w in seq:
        origin = w["origin"]
        refs = raw.get(origin, {})
        hit, active = 0, 0
        errors = {a: [] for a in "APBCD"}
        observed = {
            k: (prod(prices[ix(origin) + j][k] for j in range(1, 7)) - 10**18) / 10**16
            for k in ids
        }
        calls = {k: w["cities"][k]["forecast_pct"]["A"] for k in ids}
        risks = {k: refs[k]["scores"]["P"] for k in ids if k in refs}
        diffs = []
        for k, a in calls.items():
            y = sign(observed[k])
            hit += sign(a) == y
            active += sign(a) != 0
            preds = dict.fromkeys("APBCD", a)
            if k in risks:
                same = [j for j in risks if fold[j] == fold[k]]
                lower = sum(calls[j] < a for j in same)
                upper = sum(calls[j] <= a for j in same)
                ordered = sorted((risks[j] for j in same), reverse=True)
                probs = {
                    "B": refs[k]["scores"]["d"],
                    "C": fsum(ordered) / len(same),
                    "D": fsum(ordered[lower:upper]) / (upper - lower),
                    "P": risks[k],
                }
                for arm, p in probs.items():
                    preds[arm] = a * (1 - p) - a * p / 2
                    assert sign(preds[arm]) == sign(a) == 1
                diff = {
                    "brier_" + arm: (p - risks[k]) * (p + risks[k] - 2 * int(y < 0))
                    for arm, p in probs.items()
                    if arm != "P"
                }
                diffs.append(diff)
            for arm, forecast in preds.items():
                errors[arm].append(abs(observed[k] - forecast))
            if k in risks:
                for arm in "ABCD":
                    diffs[-1]["mae_" + arm] = errors[arm][-1] - errors["P"][-1]
        timeline.append((hit, active, errors))
        losses.append(diffs)
        wins = []
        for i, j in combinations(risks, 2):
            di, dj = sign(observed[i]) < 0, sign(observed[j]) < 0
            if fold[i] != fold[j] or di == dj:
                continue
            x, y = (i, j) if di else (j, i)
            wins.append(
                (
                    (risks[x] >= risks[y]) + (risks[x] > risks[y]),
                    (calls[x] <= calls[y]) + (calls[x] < calls[y]),
                )
            )
        rankings.append(wins)
    for tag, rows in (("all", timeline), ("recent", timeline[-70:])):
        total = len(rows) * len(ids)
        for arm, score in stats[tag].items():
            assert score["hits"] == sum(x[0] for x in rows)
            assert score["directional_n"] == sum(x[1] for x in rows)
            assert score["coverage"] == score["directional_n"] / total
            assert score["mae_pp"] == pytest.approx(
                fsum(v for _, _, e in rows for v in e[arm]) / total, abs=1e-12
            )
    pairs = stats["pairs"]
    assert pairs["months"] == sum(bool(x) for x in rankings)
    assert pairs["n"] == sum(map(len, rankings))
    for j, key in enumerate(("P", "small")):
        assert pairs[key] == sum(w[j] for m in rankings for w in m) / (2 * pairs["n"])
    assert stats["scored"] == sum(map(len, losses))
    assert not any(losses[:-156])
    for key, ref in stats["contrast"].items():
        months = [[r[key] for r in m] for m in losses[-156:]]
        assert abs(fsum(map(fsum, months)) / stats["scored"] - ref["gain"]) < 1e-12
        for width in (12, 24):
            verify_interval(months, width, ref["interval"][str(width)])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_size_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    mix = read(PARENT)["publication_proxy"]
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for stage, g in panel.items():
        z = doc["publication_proxy"][stage]
        fold = {k: name for name, ids, _ in cohorts(g["groups"]) for k in ids}
        for w in g["windows"]:
            m = ix(w["origin"]) - (2 if stage == "initial" else 1)
            assert m == ix(w["reference_month"])
            assert w["issued_on"] == (w["origin"] if stage == "initial" else dates[m])
            assert max(j for j, t in dates.items() if t <= w["issued_on"]) == m
        for key in ("primary", "other48", "market16"):
            seq = g["windows"] if key == "primary" else g["windows"][19:]
            verify(
                seq,
                g["groups"][key],
                fold,
                mix[stage]["rows"],
                z["results"][key],
                prices,
            )
        assert not any(z["checks"].values())
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
