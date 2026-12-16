"""Independent frozen-input replay for depositplace."""

from collections import Counter, defaultdict
from fractions import Fraction
from math import comb, prod

import pytest

from tests.analysis.test_city_resale_depositcurve_replay import changes, extend, source
from tests.analysis.test_city_resale_depositflow_replay import LAST as PARENT
from tests.analysis.test_city_resale_depositflow_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-depositplace-20261216-v1.json"
SHA = "cd9ff454a24892f21ed42f64872eed9eb518021163bc3d67f60f1e4983bb65de"


CENTRES = {
    "北京",
    "天津",
    "石家庄",
    "太原",
    "呼和浩特",
    "沈阳",
    "大连",
    "长春",
    "哈尔滨",
    "南京",
    "杭州",
    "宁波",
    "合肥",
    "福州",
    "厦门",
    "南昌",
    "济南",
    "青岛",
    "郑州",
    "武汉",
    "长沙",
    "广州",
    "深圳",
    "南宁",
    "海口",
    "重庆",
    "成都",
    "贵阳",
    "昆明",
    "西安",
    "兰州",
    "西宁",
    "银川",
    "乌鲁木齐",
}


def perm(values, n, actual):
    acc = {(0, 0): 1}
    for net, freq in Counter(values).items():
        nxt = Counter()
        for (size, total), count in acc.items():
            for j in range(min(n - size, freq) + 1):
                nxt[size + j, total + j * net] += count * comb(freq, j)
        acc = nxt
    return [
        sum(c for (m, v), c in acc.items() if m == n and v >= actual),
        comb(len(values), n),
    ]


def verify_place(q, keys, rows, labels, pred):
    members = CENTRES.intersection(keys)
    gains = {k: 0 for k in keys}
    same = defaultdict(list)
    first = {}
    runs = Counter()
    later = []
    non2015 = 0
    for t, batch in sorted(rows.items()):
        for k, r in batch.items():
            if k not in keys:
                continue
            v = sign(labels[t, k])
            if r["actions"] == "D":
                if t >= "2019-10":
                    later.append(v)
                continue
            same[t].append((abs(pred[t, k]), v, k))
            gains[k] += v
            if k in members:
                first.setdefault((k, r["run"]), v)
                runs[r["run"]] += v
                if not t.startswith("2015"):
                    non2015 += v
    rand = small = Fraction()
    mixed = 0
    for seq in same.values():
        n = sum(k in members for _, _, k in seq)
        rand += Fraction(n * sum(v for _, v, _ in seq), len(seq))
        mixed += 0 < n < len(seq)
        if n:
            bound = sorted(seq)[n - 1][0]
            below = [v for x, v, _ in seq if x < bound]
            tied = [v for x, v, _ in seq if x == bound]
            small += sum(below) + Fraction((n - len(below)) * sum(tied), len(tied))
    actual = sum(gains[k] for k in members)
    assert q == {
        "actual": actual,
        "random": float(rand),
        "small": float(small),
        "mixed": mixed,
        "permutation": perm(gains.values(), len(members), actual),
        "n_roster": len(members),
        "first": {"n": len(first), "net": sum(first.values())},
        "runs": dict(runs),
        "without2015": non2015,
        "placebo": {"n": len(later), "net": sum(later)},
    }


def check(g, z, prices, dates, data, lag):
    assert set(z["roster"]) == CENTRES
    labels, pred, rows = {}, {}, {}
    regimes = []
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        c = changes(data, w["issued_on"])
        one, three, five = c["changes"]
        if five < 0 and five < one and five < three:
            regimes.append(t)
        else:
            regimes.clear()
        for k, r in w["cities"].items():
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            pred[t, k] = r["forecast_pct"]["A"]
            if t < "2013-05" or sign(pred[t, k]) != -1 or five >= 0 or five >= one:
                continue
            if not all(k in prices[j] for j in range(m - 5, m + 1)):
                continue
            a = prod(2 * prices[j][k] + 1 for j in range(m - 5, m - 2))
            b = prod(2 * prices[j][k] - 1 for j in range(m - 2, m + 1))
            if a >= min(2000**3, b):
                continue
            if regimes:
                flag = "PB" if k in CENTRES else "BC"
            elif k in CENTRES:
                flag = "D"
            else:
                continue
            rows.setdefault(t, {})[k] = {
                "actions": flag,
                "deposit": c["to"],
                "run": regimes[0] if regimes else None,
            }
    assert z["rows"] == rows
    verify_stats(z, g, labels, rows)
    for name in ("primary", "other48", "market16", "donors", "external"):
        verify_place(z["signal"][name]["place"], g["groups"][name], rows, labels, pred)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_depositplace():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    data = source(doc)["records"]
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(base[s], doc["publication_proxy"][s], prices, dates, data, lag)
