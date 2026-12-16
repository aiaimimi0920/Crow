"""Independent paired-calendar and city-level replay using integer order statistics."""

from collections import Counter
from datetime import date

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_shibor_replay import daily
from tests.analysis.test_city_resale_shifront_replay import LAST as PARENT
from tests.analysis.test_city_resale_shifront_replay import SHA as PARENT_SHA

LAST = "city-resale-shiwedge-20261216-v1.json"
SHA = "0c3819e4426c3c03d81478e0097ada81acad5bc8b836f87cc0b3a92b6f130bad"
BOND = "city-bond-source-20261213-v1.json"


def snapshots(data, when, lag):
    days = [t for t in sorted(data) if t < when]
    if lag:
        days = days[:-lag]
    if (
        len(days) < 80
        or (date.fromisoformat(when) - date.fromisoformat(days[-1])).days > 14
    ):
        return None
    a, b = days[-80:-60], days[-20:]

    def measure(seq, i):
        return sum(sorted(data[t][i] for t in seq)[9:11])

    return {
        "span": [a[0], a[-1], b[0], b[-1]],
        "twice": [measure(b, i) - measure(a, i) for i in range(6)],
    }


def decisions(z, g, prices, dates, data, lag):
    moves = {}
    for w in g["windows"]:
        t = w["origin"]
        m = max(q for q, d in dates.items() if d <= w["issued_on"])
        assert m == ix(w["reference_month"])
        signal = snapshots(data, w["issued_on"], lag)
        assert signal == z["calendar"][t]
        if not signal:
            continue
        for k, r in w["cities"].items():
            f = r["forecast_pct"]["A"]
            x = prices[m][k] - 1000
            if f * x >= 0:
                continue
            h = 1 if f > 0 else -1
            a, b, c, d, e, l = [h * p / 2 for p in signal["twice"]]
            sh = a > 1 and b > 1
            sp = e > 101 and l > 101
            gov = c > 100 and d > 100
            arms = "".join(
                k for k, ok in zip("PBCD", [sp and sh, sp, sh, gov], strict=True) if ok
            )
            moves.setdefault(t, {})[k] = {"actions": arms, "local_tick": x}
    return moves


def verify_caps(z, g, moves, labels):
    for group, record in z["signal"].items():
        by_month = Counter()
        n = 0
        for w in g["windows"][0 if group == "primary" else 19 :]:
            t = w["origin"]
            for k in set(moves.get(t, {})) & set(g["groups"][group]):
                n += 1
                f = w["cities"][k]["forecast_pct"]["A"]
                v = f * labels[t, k]
                by_month[t, f > 0] += int(v < 0) - int(v > 0)
        assert record["local_only"] == {
            "n": n,
            "net": sum(by_month.values()),
            "hindsight_only": sum((+by_month).values()),
        }


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_curve_pairing():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    rates = daily(doc)
    bond = load(BOND, doc["inputs"][BOND])
    i, j = [bond["terms"].index(k) for k in ("3月", "1年")]
    data = {}
    for t, row in bond["rates"].items():
        if t in rates:
            _, a, b = rates[t]
            c, d = 100 * row[i], 100 * row[j]
            data[t] = (a, b, c, d, a - c, b - d)
    assert len(data) == doc["common_days"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for lag, report in [(0, z), (5, z["delayed"])]:
            moves = decisions(report, g, prices, dates, data, lag)
            assert moves == report["rows"]
            verify_stats(report, g, labels, moves)
            verify_caps(report, g, moves, labels)
            if not lag:
                verify_loss(z, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
