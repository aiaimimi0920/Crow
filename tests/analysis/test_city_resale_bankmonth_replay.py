"""Independent least squares via augmented rows, raw masks and outcome mean projection."""

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import permutations
from math import prod, sqrt

import numpy as np
import pytest

from tests.analysis.test_city_resale_bankfork_replay import LAST as PARENT
from tests.analysis.test_city_resale_bankfork_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_citybank_replay import LAST as BANK
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bankmonth-20261216-v1.json"
SHA = "f166befe273afeb2dc416b62b03d8a3294ce6c1f0637e98123483cf31284384f"


def fit(history, excluded, x):
    rows = []
    months = 0
    for series in history:
        eligible = [
            (v, y) for i, j, v, y in series if i not in excluded and j not in excluded
        ]
        if eligible:
            months += 1
            rows.extend(
                [np.array(v + [y - v[2]]) / sqrt(len(eligible)) for v, y in eligible]
            )
    if months < 12:
        return None
    data = np.vstack(rows)
    scores = {"D": x[2]}
    for k, j in (("P", 8), ("B", 6), ("C", 2)):
        design = np.vstack([data[:, :j], np.eye(j)])
        beta = np.linalg.lstsq(design, np.r_[data[:, -1], np.zeros(j)], rcond=None)[0]
        scores[k] = np.clip(x[2] + np.dot(x[:j], beta), 0, 1)
    return months, len(rows), scores


def loss_check(q, book, tag, keys):
    parts = {k: [] for k in keys}
    counts = {k: Counter() for k in keys}
    n = 0
    for t, batch in book.items():
        if tag != "all" and t < "2022-01":
            continue
        rows = [r for r in batch if not (tag == "others" and "北京" in r[:2])]
        n += len(rows)
        if not rows:
            for k in keys:
                parts[k].append([np.nan] * 3)
            continue
        h = np.array([r[2] for r in rows])
        for k in keys:
            err = np.array([float(r[-1][k]) - r[3] for r in rows])
            level = np.array([err[h == side].mean() for side in h])
            v = [err.mean() ** 2, level.var(), np.mean((err - level) ** 2)]
            assert sum(v) == pytest.approx(np.mean(err**2))
            parts[k].append(v)
        for (_, _, a, y, x), (_, _, b, z, v) in permutations(rows, 2):
            if a == b and y and not z:
                for k in keys:
                    counts[k][
                        "higher" if x[k] > v[k] else "lower" if x[k] < v[k] else "ties"
                    ] += 1
    assert q["n"] == n
    for k, v in parts.items():
        assert counts[k] == Counter(q["orders"][k])
        assert np.allclose(q["parts"][k], np.nanmean(v, axis=0))
    n = len(parts[keys[0]])
    rng = np.random.default_rng(20261216)
    starts = rng.integers(n, size=(4000, -(-n // 12)))
    idx = np.hstack([s[:, None] + range(12) for s in starts.T])[:, :n] % n
    for k, rec in q["contrasts"].items():
        delta = np.subtract(parts[k], parts[keys[0]])
        active = np.isfinite(delta[idx, 0]).any(axis=1)
        assert (
            sum(~active) == rec["empty"]
            and rec["months"] == np.isfinite(delta[:, 0]).sum()
        )
        draws = np.nanmean(delta[idx[active]], axis=1)
        assert np.allclose(np.percentile(draws, [2.5, 97.5], axis=0), rec["ci"])
        assert np.allclose(
            np.percentile(draws.sum(axis=1), [2.5, 97.5]), rec["total_ci"]
        )


def check(g, z, prior, quotes, dates, prices, lag):
    history, labels, moves, raw, trained = {}, {}, {}, {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        quote = quotes[t]
        if quote:
            assert quote["last"] < w["issued_on"]
        for k in w["cities"]:
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
        seq = [
            u
            for u in history
            if ix(u) + 6 < m
            and max(dates[ix(u) + j] for j in range(1, 7)) < w["issued_on"]
        ][-36:]
        last, series = z["fits"][t]
        assert last == (seq[-1] if seq else None)
        stored = {(i, j): info for i, j, info in series}
        assert len(stored) == len(series)
        raw[t], trained[t], history[t] = [], [], []
        decisions = defaultdict(list)
        for i, j, v in prior[t][1]:
            if not v:
                continue
            y = int(labels[t, i] * labels[t, j] < 0)
            a, b = (w["cities"][k]["forecast_pct"]["A"] for k in (i, j))
            h = sign(a)
            u, r = [1 / (1 + abs(val)) for val in (a, b)]
            spread = sum(quote["votes"][i][1]) - sum(quote["votes"][j][1])
            base, analogue = map(Fraction, (v["b"], v["q"]))
            x = [
                1,
                h,
                float(base),
                float(analogue) - float(base),
                u + r,
                abs(r - u),
                h * (r - u),
                spread / 42,
            ]
            history[t].append((i, j, x, y))
            raw[t].append((i, j, h, y, {"b": base, "q": analogue, "0": 0}))
            ref = stored.pop((i, j))
            ans = (
                fit([history[d] for d in seq], {i, j, "北京"}, x)
                if len(seq) == 36
                else None
            )
            if ans is None:
                assert ref is None
                continue
            months, n, p = ans
            assert months == ref["months"] and n == ref["n"]
            assert p == pytest.approx(ref["scores"], abs=1e-11)
            trained[t].append((i, j, h, y, p))
            for k in (i, j):
                decisions[k].append(
                    "".join(
                        key
                        for key in "PBCD"
                        if p[key] > 0.5 and k == (i if h < 0 else j)
                    )
                )
        assert not stored
        for k, d in decisions.items():
            moves.setdefault(t, {})[k] = {
                "n": len(d),
                "actions": "".join(
                    a for a in "PBCD" if sum(a in v for v in d) > len(d) / 2
                ),
            }
    assert moves == z["rows"]
    verify_stats(z, g, labels, moves)
    for tag in ("all", "late", "others"):
        loss_check(z["matched"][tag], raw, tag, "qb0")
        loss_check(z["trained"][tag], trained, tag, "PBCD")


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_bankmonth():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(PARENT)["publication_proxy"]
    quotes = read(BANK)["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(
            base[s],
            doc["publication_proxy"][s],
            prior[s]["pairs"],
            quotes[s]["quotes"],
            dates,
            prices,
            lag,
        )
