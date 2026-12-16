"""Independent frozen-input replay for localbond."""

import json
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
from itertools import pairwise
from math import prod
from pathlib import Path
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_depositcurve_replay import checked, extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats
from tests.analysis.test_city_resale_placecontrol_replay import LAST as PARENT
from tests.analysis.test_city_resale_placecontrol_replay import SHA as PARENT_SHA

LAST = "city-resale-localbond-20261216-v1.json"
SHA = "35b21c2357db84c420f92093068428c7230d12e405c17d067c23efb21b01b879"


SOURCE = "docs/analysis/six-month/CITY_RESALE_LOCALBOND_SOURCES_20261216.json"


def originals(root):
    from python_calamine import CalamineWorkbook

    data = json.loads(checked(SOURCE, load(LAST, SHA)))

    def raw(path, info):
        body = (root / path).read_bytes()
        assert sha256(body).hexdigest() == info["sha256"]
        assert info == json.loads(
            (
                root
                / (
                    path.removesuffix(".json") + ".meta.json"
                    if path.endswith(".json")
                    else path + ".json"
                )
            ).read_bytes()
        )
        return body

    catalog = data["catalog"]
    book = catalog["url"].split("/")[-1]
    raw(book, catalog)
    rows = (
        CalamineWorkbook.from_path(str(root / book))
        .get_sheet_by_name("指数代码")
        .to_python()
    )

    def series(code, freq, info):
        assert (
            info["url"]
            == f"https://hq.cnindex.com.cn/market/market/getIndexDailyDataWithDataFormat?indexCode={code}&startDate=2020-06-03&endDate=2026-04-30&frequency={freq}"
        )
        obj = json.loads(raw(f"{code}-{freq}.json", info), parse_float=Fraction)
        assert obj["data"]["indexCode"] == code
        values = [
            dict(zip(obj["data"]["item"], row, strict=True))
            for row in obj["data"]["data"]
        ]
        prices = {r["timestamp"]: r["close"] * 10000 for r in values}
        assert len(prices) == len(values) == obj["total"]
        return (
            prices,
            {r["timestamp"]: r["chg"] * 10000 for r in values},
            obj["data"]["indexName"],
        )

    dates = sorted(series("399317", "day", data["market"])[0])
    assert dates == list(data["closes_1e4"]) and len(dates) == 1433
    for j, k in enumerate(data["columns"]):
        code = str(922111 + j)
        r = data["series"][k]
        (info,) = [v for v in rows if v[0] == int(code)]
        assert str(info[17]) == r["launch"] == "2020-06-03"
        prices, chg, name = series(code, "day", r["daily"])
        assert (
            name == r["name"] == info[1] and name.replace(" ", "") == k + "省地债(净价)"
        )
        assert sorted(prices) == dates
        err = {}
        for i, t in enumerate(dates):
            assert prices[t] == data["closes_1e4"][t][j]
            delta = prices[t] - prices[dates[i - 1]] - chg[t]
            if i and abs(delta) > 1:
                err[t] = delta
        assert err == r["discrepancies"] and set(err) == {"2021-09-02", "2023-12-01"}
        months = series(code, "month", r["monthly"])[0]
        ends = sorted({t[:7]: t for t in dates}.values())[-16:]
        assert months == {t: prices[t] for t in ends}
    print("verified catalog, calendar, 21495 daily and 240 monthly closes")


def panel(matrix, at):
    days = [t for t in matrix if t < at][-22:]
    if len(days) < 22:
        return {"status": "short"}
    if "2021-09-02" in days[1:] or "2023-12-01" in days[1:]:
        return {"status": "conflict"}

    def change(a, b):
        return [Fraction(y - x, x) for x, y in zip(matrix[a], matrix[b], strict=True)]

    span = change(days[0], days[-1])
    order = sorted(span)
    sides = [int(r > order[-3]) - int(r < order[2]) for r in span]
    votes = np.zeros((2, 15), dtype=int)
    counts = [0, 0]
    for a, b in pairwise(days):
        returns = change(a, b)
        mid = sorted(returns)[7]
        if mid:
            i = int(mid > 0)
            counts[i] += 1
            votes[i] += [int(x > mid) - int(x < mid) for x in returns]
    return {
        "start": days[0],
        "last": days[-1],
        "status": "ok",
        "votes": votes.tolist(),
        "counts": counts,
        "side": sides,
    }


def compare(q, keys, provinces, columns, months, rows):
    assert q["cities"] == sorted(k for k in keys if provinces[k] in columns)
    assert q["clock"] == Counter(v["status"] for v in months.values())
    data = []
    for t, signal in months.items():
        if signal["status"] != "ok":
            continue
        side = defaultdict(list)
        for p, h in zip(columns, signal["side"], strict=True):
            group = [rows[t, k] for k in keys if provinces[k] == p]
            if group:
                side[h].append([mean(v) for v in zip(*group, strict=True)])
        if not side[1] or not side[-1]:
            assert q["contrasts"][t] is None
            data.append([np.nan] * 3)
        else:
            contrast = [
                mean(a) - mean(b)
                for a, b in zip(
                    zip(*side[1], strict=True), zip(*side[-1], strict=True), strict=True
                )
            ]
            np.testing.assert_allclose(q["contrasts"][t], contrast, atol=1e-12)
            data.append(contrast)
    n = len(data)
    mat = np.array(data)
    z = q["summary"]
    assert (
        n == z["n"] == len(q["contrasts"])
        and z["months"] == np.isfinite(mat[:, 0]).sum()
    )
    starts = np.random.default_rng(20261216).integers(0, n, (4000, (n + 11) // 12))
    samples = np.concatenate([(s[:, None] + range(12)) % n for s in starts.T], axis=1)[
        :, :n
    ]
    draws = mat[samples]
    valid = np.isfinite(draws[:, :, 0]).any(axis=1)
    assert z["empty"] == sum(~valid)
    np.testing.assert_allclose(z["mean"], np.nanmean(mat, axis=0), atol=1e-12)
    np.testing.assert_allclose(
        z["ci"],
        np.percentile(np.nanmean(draws[valid], axis=1), [2.5, 97.5], axis=0),
        atol=1e-12,
    )


def check(g, z, regions, prices, dates, lag, data):
    truth, moves, months, rows = {}, {}, {}, {}
    prov = {k: p for p, keys in regions.items() for k in keys}
    cols = data["columns"]
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        signals = months[t] = panel(data["closes_1e4"], w["issued_on"])
        for k, r in w["cities"].items():
            y = truth[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            a = r["forecast_pct"]["A"]
            rows[t, k] = [(prices[m + 1][k] - 1000) / 10, y, y - a]
            h = sign(a)
            if (
                signals["status"] != "ok"
                or prov[k] not in cols
                or h * sign(prices[m][k] - 1000) != -1
            ):
                continue
            i = cols.index(prov[k])
            side = signals["side"][i]
            ballot = {sign(seq[i]) for seq in signals["votes"]}
            actions = (
                ("P" if side == -h and ballot == {-h} else "")
                + ("B" if side == -h else "")
                + ("C" if ballot == {-h} else "")
                + ("D" if side == h and ballot == {h} else "")
            )
            if actions:
                moves.setdefault(t, {})[k] = {"actions": actions, "province": prov[k]}
    assert months == z["calendar"] and moves == z["rows"]
    verify_stats(z, g, truth, moves)
    compare(z["combined"], prov, prov, cols, months, rows)
    for k, q in z["signal"].items():
        compare(q["mechanism"], g["groups"][k], prov, cols, months, rows)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_localbond():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    regions = read("city-resale-ridership-source-20261214-v1.json")["regions"]
    data = json.loads(checked(SOURCE, doc))
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(base[s], doc["publication_proxy"][s], regions, prices, dates, lag, data)


if __name__ == "__main__":
    import sys

    originals(Path(sys.argv[1]))
