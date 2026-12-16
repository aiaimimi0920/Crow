from collections import defaultdict
from datetime import datetime, timedelta, timezone
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_bearvintage_replay import LAST as PARENT
from tests.analysis.test_city_resale_bearvintage_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bearvintage_replay import check_scores, runs
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-bearrelay-20261216-v1.json"
SHA = "bb78b10195928ad09cb40ac88a9a9bcf987e119712081e5da5470ede431301b8"


KEYS = ("primary", "other48", "market16")


def raw(doc, dates):
    def records(name):
        return load(name, doc["inputs"][name])["sources"]

    bands = {}
    for name in (
        "nbs-size-early-20261212-v1.json",
        "nbs-size-201301-201306-v1.json",
        "nbs-size-201912-202610-v1.json",
        "city-size-fill-source-20261212-v1.json",
        "city-transfer-source-20261213-v1.json",
        "city-barometer-source-20261213-v1.json",
        "city-timing-source-20261213-v2.json",
        "city-resistance-source-20261213-v1.json",
        "city-resale-sizesort-source-20261214-v1.json",
    ):
        for r in records(name):
            m = ix(r["observation_month"])
            public = r.get("public_by_day")
            if public is None:
                public = (
                    datetime.fromisoformat(r["published_at"])
                    .astimezone(timezone(timedelta(hours=8)))
                    .date()
                    .isoformat()
                )
            assert dates[m] == public
            for i, b in enumerate(("90m2及以下", "90-144m2", "144m2以上"), 1):
                for k, v in r["bands"][b].items():
                    assert (m, k, i) not in bands
                    bands[m, k, i] = (
                        None
                        if v is None or (m, k, i) == (ix("2017-02"), "大理", 1)
                        else round(10 * v)
                    )
    fresh = {}
    for name in (
        "city-newhome-dual-source-20261213-v1.json",
        "city-newhome-reference-20261214-v1.json",
    ):
        for r in records(name):
            m = ix(r["observation_month"])
            assert r["public_by_day"] == dates[m]
            for k, v in r["ticks"].items():
                assert (m, k) not in fresh
                fresh[m, k] = v[0]
    return bands, fresh


def rank(series, k, pools):
    if k not in series:
        return None
    own, lower = series[k]
    result = []
    ok = lower > 8000000000
    for keys, least in zip(pools, (50, 14), strict=True):
        sample = (keys & series.keys()) - {k}
        losses = sum(series[j][0] >= own for j in sample)
        ok = ok and len(sample) >= least and losses * 4 <= len(sample)
        result.append([len(sample) - losses, len(sample)])
    return [own, lower, result, ok]


def check_sheet(g, w, stage, bands, new, prices, dates, fs, spans, expected):
    t = w["origin"]
    m = ix(t) - (2 if stage == "initial" else 1)
    assert dates[m] <= w["issued_on"] < dates[m + 1]
    pools = [set(g["groups"][j]) for j in ("joint", "market16")]
    columns = [{} for _ in range(4)]
    for k in w["cities"]:
        for i, col in enumerate(columns):
            v = [bands[j, k, i] if i else prices[j][k] for j in range(m - 2, m + 1)]
            if None not in v:
                col[k] = (prod(v), prod(x * 2 - 1 for x in v))
    for k in w["cities"]:
        n = spans.get((ix(t), k))
        prev = g["windows"][ix(t) - ix("2011-10") - 1]["origin"]
        f = fs[stage, prev, k]["R"]
        if not n or (n == 1 and f <= 0):
            continue
        r = expected.pop((t, k))
        assert (n, f, fs[stage, t, k]["R"]) == (r["span"], r["previous"], r["forecast"])
        ranks = [rank(col, k, pools) for col in columns]
        assert ranks == r["series"]
        fresh = [new[j, k] for j in range(m - 2, m + 1)]
        assert prod(fresh) == r["new"]
        assert prod(v * 2 + 1 for v in fresh) == r["new_high"]
        arms = set()
        if ranks[0][3]:
            arms.add("B")
        if all(x and x[1] > 2000**3 for x in ranks[1:]):
            arms.add("C")
            if all(x[3] for x in ranks[1:]):
                arms.add("P")
                if ranks[0][1] > r["new_high"]:
                    arms.add("D")
        assert set(r["actions"]) == arms


def verify(tag, q, keys, g, stage, fs, truth, rows):
    data = {
        (t, k): r
        for (t, k), r in rows.items()
        if (
            r["span"] == 1
            if tag == "first"
            else r["span"] >= 6
            if tag == "long"
            else 2 <= r["span"] < 6
        )
    }
    by = defaultdict(list)
    for (t, k), r in data.items():
        assert r["net"] == sign(truth[t, k])
        by[t].append(r)
    top = []
    for t, batch in by.items():
        n = sum("P" in r["actions"] for r in batch)
        if n:
            scores = sorted(r["net"] for r in batch)
            top.append(
                [t, n, len(scores), sum(scores[-n:]), sum(scores) * n / len(scores)]
            )
    assert top == q["matched"]["by_month"]
    assert sum(x[3] for x in top) == q["matched"]["best"]
    assert fsum(x[4] for x in top) == q["matched"]["expected"]
    seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
    for v, batch in (("all", seq), ("recent", seq[-70:]), ("late", seq[-52:])):
        check_scores(q[v], keys, batch, fs, stage, truth, data)
        chosen = [
            r for (t, k), r in data.items() if t >= batch[0] and "P" in r["actions"]
        ]
        assert q[v]["without_two"]["net"] == sum(
            r["net"] for r in chosen if r["city"] not in ("北京", "武汉")
        )
        assert q[v]["audit"]["P"]["n"] == len(chosen)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_bearrelay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    bands, new = raw(doc, dates)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for stage, g in panel.items():
        truth = outcomes(stage, g, prices, dates)
        spans = runs(g, stage, fs)
        expected = {}
        for group in KEYS:
            keys = g["groups"][group]
            z = doc["publication_proxy"][stage][group]
            rows = {(r["origin"], r["city"]): r for r in z["ledger"]}
            assert len(rows) == len(z["ledger"]) and not (expected.keys() & rows.keys())
            assert all(k in keys for t, k in rows)
            expected.update(rows)
            for tag in ("first", "short", "long"):
                verify(tag, z[tag], keys, g, stage, fs, truth, rows)
        for w in g["windows"][20:]:
            check_sheet(g, w, stage, bands, new, prices, dates, fs, spans, expected)
        assert not expected
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
