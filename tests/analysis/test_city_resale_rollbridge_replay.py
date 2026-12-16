"""Recompute sparse turns and both overlap tests from the publication tapes."""

from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine
from tests.analysis.test_city_resale_bearvintage_replay import check_scores
from tests.analysis.test_city_resale_ferngrid_replay import LAST as PARENT
from tests.analysis.test_city_resale_ferngrid_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_fernpanel_replay import LAST as PANEL
from tests.analysis.test_city_resale_fernpanel_replay import SHA as PANEL_SHA
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    plans,
    sign,
)

LAST = "city-resale-rollbridge-20261216-v1.json"
SHA = "54dcf31dd9f5c0258476a7742653b88cb9cbbadd0518786b43770b6efdf9ff92"


def mask(old, now, ticks, stress):
    if None in ticks:
        return ""
    with localcontext() as ctx:
        ctx.prec = 70
        x, y = [1 + Decimal(str(v)) / 100 for v in (old, now)]
        shift = Decimal(sign(now)) / 2 if stress else 0

        def test(start, end):
            return sign(x * y * (end + shift) - (start - shift)) == sign(old)

        c = test(*ticks[:2])
        d = test(*ticks[2:])
        return (
            ("P" if c and d else "")
            + ("B" if sign(x * y - 1) == sign(old) else "")
            + ("C" if c else "")
            + ("D" if d else "")
        )


def verify_row(r, a, g, s, fs, prices, dates, truth):
    t, k = r["origin"], r["city"]
    w = g["windows"][ix(t) - ix("2011-10")]
    u = r["prior"]
    assert w["origin"] == t and ix(u) + 1 == ix(t)
    m = ix(t) - (2 if s == "initial" else 1)
    assert m == ix(r["month"]) == ix(w["reference_month"])
    assert dates[m] <= r["issued"] == w["issued_on"] < dates[m + 1]
    months = (ix(t) - 12, ix(t) - 6, m - 6, m)
    assert all(dates[i] <= r["issued"] for i in months)
    ticks = [prices[i].get(k) for i in months]
    assert ticks == r["ticks"]
    pool = sorted(g["groups"]["other48"])
    peers = [
        j
        for i, j in enumerate(pool)
        if (k not in pool or i % 3 != pool.index(k) % 3)
        and fs[s, t, j]["R"] * fs[s, u, j]["R"] < 0
    ]
    assert r["peers"] == peers
    x, y = fs[s, u, k]["R"], fs[s, t, k]["R"]
    assert x * y < 0 and (x, y) == (r["old"], r["R"])
    assert r["rules"] == mask(x, y, ticks, True)
    assert r["nominal"] == mask(x, y, ticks, False)
    assert r["actions"] == (r["rules"] if len(peers) <= 1 else "")
    assert r["status"] == (
        "cold" if a["p"] is None else "alert" if "P" in a["actions"] else "quiet"
    )
    assert all(
        r[j] == a[j]
        for j in (
            "origin",
            "stage",
            "city",
            "month",
            "issued",
            "h",
            "truth",
            "R",
            "adverse",
            "net",
        )
    )
    b, c = truth[u, k], truth[t, k]
    assert r["correct"] == [sign(x * b), sign(y * c)]
    assert r["changed"] == (b * c < 0)
    assert r["net"] == -sign(y * c)
    assert r["adverse"] == -sign(y) * sign(
        prod(2 * prices[i][k] + sign(y) for i in range(ix(t) + 1, ix(t) + 7)) - 2000**6
    )
    assert r["delta"] == pytest.approx(abs(y / 2 + c) - abs(y - c), abs=1e-10)
    assert r["half"] == pytest.approx(abs(y / 2 - c) - abs(y - c), abs=1e-10)


def verify_sum(q, rows):
    assert q["n"] == len(rows)
    assert q["missing"] == sum(None in r["ticks"] for r in rows)
    assert q["pairs"] == Counter(f"{r['correct'][0]},{r['correct'][1]}" for r in rows)
    assert q["changes"] == sum(r["changed"] for r in rows)
    assert q["wrong"] == sum(r["correct"][1] < 0 for r in rows)
    for j in ("net", "adverse", "half", "flip"):
        assert q[j] == pytest.approx(
            fsum(r["delta" if j == "flip" else j] for r in rows)
        )


def stats(v, part):
    for a in "PBCD":
        selected = [r for r in part if a in r["actions"]]
        verify_sum(v["selected"][a], selected)
        audit = v["audit"][a]
        for j in ("net", "adverse", "n"):
            assert audit[j] == v["selected"][a][j]
        assert audit["drop_six"] == min(
            [audit["net"]]
            + [
                sum(
                    r["net"]
                    for r in selected
                    if not start <= ix(r["origin"]) < start + 6
                )
                for start in {ix(u["origin"]) - j for u in selected for j in range(6)}
            ]
        )
    for i, q in v["buckets"].items():
        data = [r for r in part if min(2, len(r["peers"])) == int(i)]
        verify_sum(q["all"], data)
        for j in ("bridge", "nominal"):
            verify_sum(
                q[j], [r for r in data if "P" in r["rules" if j == "bridge" else j]]
            )
        for j, z in q["status"].items():
            verify_sum(z, [r for r in data if r["status"] == j])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_bridge():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA and doc["inputs"][PANEL] == PANEL_SHA
    prior = load(PANEL, PANEL_SHA)["publication_proxy"]
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    paired = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        for group in GROUPS:
            keys = g["groups"][group]
            q = results[s][group]
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            assert len(rows) == len(q["ledger"])
            windows = [w["origin"] for w in g["windows"]]
            assert set(rows) == {
                (t, k)
                for i, t in enumerate(windows)
                if i >= 20
                for k in keys
                if fs[s, t, k]["R"] * fs[s, windows[i - 1], k]["R"] < 0
            }
            for r, a in zip(q["ledger"], prior[s][group]["ledger"], strict=True):
                verify_row(r, a, g, s, fs, prices, dates, truth)
            paired[group].extend(rows.values())
            for tag, n in (
                ("all", 175 if group == "primary" else 156),
                ("recent", 70),
                ("late", 52),
            ):
                check_scores(q[tag], keys, windows[-n:], fs, s, truth, rows)
                stats(q[tag], [r for (t, k), r in rows.items() if t >= windows[-n]])
    for group, rows in paired.items():
        for z in results.values():
            assert z[group]["paired"] == combine(rows)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
