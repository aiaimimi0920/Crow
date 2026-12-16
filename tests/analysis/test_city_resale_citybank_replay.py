"""Independent bank source, clock, paired outcome and matching verification."""

import json
from fractions import Fraction
from hashlib import sha256
from math import prod
from pathlib import Path
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_bondmargin_replay import LAST as PARENT
from tests.analysis.test_city_resale_bondmargin_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_depositcurve_replay import checked, extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-citybank-20261216-v1.json"
SHA = "7a3445282f35d5957a35bde878335706b7c648c485eeff3bf1e13a375ce431f4"
FACTS = "docs/analysis/six-month/CITY_RESALE_CITYBANK_SOURCES_20261216.json"
BIG = {"中国", "建设", "工商", "农业"}


def original(root):
    data = json.loads(checked(FACTS, load(LAST, SHA)))

    def raw(name, meta):
        b = (root / (name + ".json")).read_bytes()
        assert sha256(b).hexdigest() == meta["sha256"]
        assert meta == json.loads((root / (name + ".meta.json")).read_bytes())
        return json.loads(b)

    market = raw("calendar", data["calendar"])["data"]
    assert market["indexCode"] == "399317"
    assert sorted(r[0] for r in market["data"]) == data["days"]
    total = monthly = 0
    for k, obj in data["banks"].items():
        code = obj["code"]
        ticker = ("sz" if code[0] == "0" else "sh") + code
        days = {}
        month = {}
        for tag, rec in obj["raw"].items():
            freq = "month" if tag == "month" else "day"
            assert (
                rec["url"].endswith(",640,") and f"param={ticker},{freq}," in rec["url"]
            )
            src = raw(code + "-" + tag, rec)["data"][ticker]
            assert src["qt"][ticker][1:3] == [k + "银行", code]
            for t, o, c, *_ in src[freq]:
                db = month if tag == "month" else days
                assert t not in db
                db[t] = [Fraction(o) * 100, Fraction(c) * 100]
        assert days == obj["cents"] and days.keys() <= set(data["days"])
        by = {}
        for t in sorted(days):
            by.setdefault(t[:7], []).append(t)
        assert month == {v[-1]: [days[v[0]][0], days[v[-1]][1]] for v in by.values()}
        total += len(days)
        monthly += len(month)
    assert (total, monthly) == (43440, 2160)
    print("verified", total, "daily", monthly, "monthly")


def reconstruct(days, banks, issue):
    dates = [d for d in days if d < issue][-21:]
    ids = {
        k
        for k, q in banks.items()
        if all(t in q for t in dates) and sum(d < dates[0] for d in q) >= 21
    }
    cities = ids - BIG
    if not BIG <= ids or len(cities) < 3:
        return None
    votes = {k: [[0, 0, 0], [0, 0, 0]] for k in cities}
    for i, d in enumerate(dates):
        daily = {k: Fraction(banks[k][d][1], banks[k][d][0]) - 1 for k in ids}
        for k in cities:
            for j, peers in enumerate([BIG, cities - {k}]):
                arr = sorted(daily[p] for p in peers)
                twice = arr[len(arr) // 2] + arr[(len(arr) - 1) // 2]
                votes[k][j][i // 7] += int(2 * daily[k] > twice) - int(
                    2 * daily[k] < twice
                )
    return {"start": dates[0], "last": dates[-1], "votes": votes}


def bounds(rows, certificates):
    for tag, proof in certificates.items():

        def above(i, j, tag=tag):
            a, b = rows[i], rows[j]
            return (
                (tag == "all" or a["h"] == b["h"])
                and a["big"] <= b["big"]
                and a["peer"] <= b["peer"]
            )

        pairs = proof["pairs"]
        assert len({i for pair in pairs for i in pair}) == 2 * len(pairs)
        for i, j in pairs:
            assert rows[i]["net"] == 1 and rows[j]["net"] == -1 and above(i, j)
        chosen = set(proof["selected"])
        rest = set(range(len(rows))) - chosen
        assert not any(above(i, j) for i in chosen for j in rest)
        assert (
            proof["max_net"]
            == sum(r["net"] == 1 for r in rows) - len(pairs)
            == sum(rows[i]["net"] for i in chosen)
        )


def paired(z, states):
    for tag, stats in z["mechanism"].items():
        history = []
        count = 0
        for t, values in states.items():
            if tag == "late" and t < "2022-01":
                continue
            items = [v for k, v in values.items() if tag != "others" or k != "北京"]
            rows = [
                [x - y for x, y in zip(a[2:], b[2:], strict=True)]
                for a in items
                for b in items
                if a[0] == b[0] and a[1] > b[1]
            ]
            rec = stats["contrasts"][t]
            assert rec["n"] == len(rows)
            count += len(rows)
            if rows:
                v = [mean(xs) for xs in zip(*rows, strict=True)]
                assert np.allclose(v, rec["mean"], atol=1e-10, rtol=0)
                history.append(v)
            else:
                assert rec["mean"] is None
                history.append([np.nan] * 4)
        series = np.array(history)
        assert (
            count == stats["pairs"]
            and np.isfinite(series[:, 0]).sum() == stats["months"]
        )
        assert np.allclose(np.nanmean(series, axis=0), stats["mean"])
        n = len(series)
        ids = np.random.default_rng(20261216).integers(n, size=(4000, -(-n // 12)))
        idx = np.stack([(ids[:, j // 12] + j % 12) % n for j in range(n)], axis=1)
        active = np.isfinite(series[idx, 0]).any(axis=1)
        assert (~active).sum() == stats["empty"]
        draws = np.nanmean(series[idx[active]], axis=1)
        assert np.allclose(np.percentile(draws, [2.5, 97.5], axis=0), stats["ci"])


def check(g, z, lag, dates, prices, data):
    banks = {k: r["cents"] for k, r in data["banks"].items()}
    moves, labels, states = {}, {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, v in dates.items() if v <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        quote = reconstruct(data["days"], banks, w["issued_on"])
        assert z["quotes"][t] == quote
        states[t] = {}
        for k, r in w["cities"].items():
            y = labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            a = r["forecast_pct"]["A"]
            h = sign(a)
            if not h or not quote or k not in quote["votes"]:
                continue
            b, c = quote["votes"][k]
            states[t][k] = [
                h,
                sum(c),
                (prices[m + 1][k] - 1000) / 10,
                y,
                sign(y),
                y - a,
            ]
            if (prices[m][k] - 1000) * h >= 0:
                continue
            x = [u * h for u in b]
            v = [u * h for u in c]
            tests = [max(x + v) < 0, max(x) < 0, max(v) < 0, min(x + v) > 0]
            actions = "".join(k for k, yes in zip("PBCD", tests, strict=True) if yes)
            moves.setdefault(t, {})[k] = {
                "big": -max(x),
                "peer": -max(v),
                "actions": actions,
            }
    assert z["rows"] == moves
    verify_stats(z, g, labels, moves)
    paired(z, states)
    for name, q in z["signal"].items():
        rows = z["audit"][name]["ledger"]
        expected = {
            (t, k) for t, v in moves.items() for k in v if k in g["groups"][name]
        }
        for r in rows:
            t, k = r["origin"], r["city"]
            expected.remove((t, k))
            assert all(r[j] == x for j, x in moves[t][k].items())
            assert r["net"] == -r["h"] * sign(labels[t, k])
        assert not expected
        bounds(rows, q["bounds"])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_citybank():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]
    data = json.loads(checked(FACTS, doc))

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(base[s], doc["publication_proxy"][s], lag, dates, prices, data)


if __name__ == "__main__":
    import sys

    original(Path(sys.argv[1]))
