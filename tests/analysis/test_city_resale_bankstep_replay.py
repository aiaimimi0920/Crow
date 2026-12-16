"""Independent four-endpoint replay and common-support decomposition."""

from datetime import date, timedelta
from functools import lru_cache
from itertools import product
from math import prod

import pytest

from tests.analysis.test_city_resale_bankbook_replay import books
from tests.analysis.test_city_resale_banklead_replay import (
    GEO,
    province_books,
    verify_groups,
)
from tests.analysis.test_city_resale_banklead_replay import LAST as PARENT
from tests.analysis.test_city_resale_banklead_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bankyear_replay import constant
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-bankstep-20261216-v1.json"
SHA = "e44191aec529673eed60e1535cad9b9d5bc92443f8f95b9c45b145c1bda51f24"


@lru_cache(None)
def votes(nums, width):
    series = [[], [], [], []]
    for errors in product((-width, width), repeat=8):
        a, b, c, d, x, y, z, w = [2 * n + e for n, e in zip(nums, errors, strict=True)]
        for col, v in zip(
            series,
            (
                a * d * y * z - b * c * x * w,
                a * y - b * x,
                a * d - b * c,
                x * w - y * z,
            ),
            strict=True,
        ):
            col.append(v)
    return [constant(v) for v in series]


def extract(rows, at, delay, k, regional):
    def day(r):
        return (date.fromisoformat(r["available"]) if regional else r[0]) + timedelta(
            days=delay
        )

    visible = {m: r for m, r in rows.items() if day(r) < date.fromisoformat(at)}
    if not visible or regional and max(visible) < ix(at) - 2:
        return {"state": "unavailable"}
    j = max(visible)
    result = {"month": visible[j]["month"] if regional else visible[j][2]}
    if j < ix(at) - 2:
        return dict(result, state="stale")
    cuts = ["2015-01", "2023-01", "2025-01"] + (["2026-03"] if k == "北京" else [])
    if any(j - 13 < ix(c) <= j for c in cuts):
        return dict(result, state="break")
    months = (j, j - 12, j - 1, j - 13)
    if not visible.keys() >= set(months):
        return dict(result, state="missing")
    parts = [visible[i] for i in months]
    if regional:
        if any(r["status"] != "ok" for r in parts):
            return dict(result, state="invalid")
        if not all(r["scope"] == parts[0]["scope"] for r in parts):
            return dict(result, state="currency")
    keys = ("total", "a") if regional else (1, 3)
    nums = tuple(int(r[key]) for key in keys for r in parts)
    suspect = (
        k == "武汉"
        and not regional
        and any(ix("2021-04") <= i <= ix("2021-08") for i in months)
    )
    return dict(
        result,
        state="ready",
        latest=str(max(map(day, parts))),
        ratio_votes=votes(nums, 10 if regional else 1),
        annual={"suspect": suspect},
    )


def decisions(g, dates, prices, banks, delay, regional):
    moves = {}
    names = GEO if regional else {k: k for k in banks}
    for w in g["windows"]:
        t = w["origin"]
        m = max(j for j, d in dates.items() if d <= w["issued_on"])
        for p, keys in names.items():
            snap = extract(banks[p], w["issued_on"], delay, p, regional)
            if regional:
                snap["province"] = p
            for k in keys.split():
                if k not in w["cities"]:
                    continue
                f = w["cities"][k]["forecast_pct"]["A"]
                if f * (prices[m][k] - 1000) <= 0:
                    continue
                a, b, c, d = [v * f for v in snap.get("ratio_votes", [0] * 4)]
                checks = (min(b, c, d) > 0, min(c, d) > 0, b > 0, max(c, d) < 0)
                flags = "".join(
                    key for key, ok in zip("PBCD", checks, strict=True) if ok and a < 0
                )
                moves.setdefault(t, {})[k] = dict(snap, actions=flags)
    return moves


def compare(z, g, labels, moves, prior):
    for tag, q in z["signal"].items():
        cases = []
        for w in g["windows"][0 if tag == "primary" else 19 :]:
            t = w["origin"]
            for k, r in moves.get(t, {}).items():
                if k not in g["groups"][tag]:
                    continue
                f = w["cities"][k]["forecast_pct"]["A"]
                y = labels[t, k]
                old = prior["rows"][t][k]
                assert old.get("month") == r.get("month")
                cases.append(
                    (
                        t,
                        old,
                        r,
                        int(f * y < 0) - int(f * y > 0),
                        abs(y + f / 2) - abs(y - f),
                    )
                )

        def check(data, rows):
            assert data["n"] == len(rows)
            assert data["net"] == sum(x[3] for x in rows)
            assert data["rescued"] == sum(x[3] > 0 for x in rows)
            assert data["harmed"] == sum(x[3] < 0 for x in rows)
            assert data["delta"] == pytest.approx(sum(x[4] for x in rows), abs=1e-8)

        after = [x for x in cases if x[0] >= "2023-03"]
        assert q["after"]["eligible"] == len(after)
        check(q["after"]["ready"], [x for x in after if "ratio_votes" in x[2]])
        check(q["after"]["P"], [x for x in after if "P" in x[2]["actions"]])
        for a, b, key in [(1, 1, "both"), (0, 1, "added"), (1, 0, "lost")]:
            sample = [
                x
                for x in cases
                if ("ratio_votes" in x[1]) == a and ("ratio_votes" in x[2]) == b
            ]
            data = q["support"][key]
            assert data["n"] == len(sample)
            for i, side in enumerate(["prior", "new"], 1):
                check(data[side], [x for x in sample if "P" in x[i]["actions"]])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_step():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    prior = load(PARENT, PARENT_SHA)["publication_proxy"]
    panel, dates, prices = context(doc)
    local = books(doc, "total")
    banks = province_books(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        for regional, src in [(False, local), (True, banks)]:
            now, old = doc["publication_proxy"][stage], prior[stage]
            if regional:
                now, old = now["province"], old["province"]
            for delay, q, parent in [
                (0, now, old),
                (7, now["delayed"], old["delayed"]),
            ]:
                moves = decisions(g, dates, prices, src, delay, regional)
                assert moves == q["rows"]
                verify_stats(q, g, labels, moves)
                verify_groups(q, g, labels, moves)
                compare(q, g, labels, moves, parent)
                if not delay:
                    verify_loss(q, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_post_break_headroom():
    """Descriptive only: a high score can be a result of a one-sided market."""
    data, dates, prices = context(load(LAST, SHA))
    expected = {
        "primary": (152, 142, 7, (150, 152, 0, 0, 0), (150, 151, 0, 0, 0)),
        "other48": (1824, 1793, 25, (1793, 1797, 22, 12, 19), (1796, 1799, 20, 14, 13)),
        "market16": (608, 600, 3, (598, 598, 5, 3, 5), (598, 598, 5, 3, 5)),
    }
    for stage, g in data.items():
        labels = outcomes(stage, g, prices, dates)
        for tag, (n, down, up, early, late) in expected.items():
            rows = []
            for w in g["windows"]:
                t = w["origin"]
                if t[:7] < "2023-03":
                    continue
                m = max(j for j, day in dates.items() if day <= w["issued_on"])
                for k in g["groups"][tag]:
                    f = w["cities"][k]["forecast_pct"]
                    y = labels[t, k]
                    assert f["A"] and y
                    ticks = [prices[ix(t) + i][k] for i in range(1, 7)]
                    lo, hi = [prod(2 * x + e for x in ticks) - 2000**6 for e in (-1, 1)]
                    wrong = f["A"] * y < 0 and lo * hi > 0
                    rows.append(
                        (
                            y < 0,
                            lo > 0,
                            f["J"] * y > 0,
                            f["A"] * y > 0,
                            wrong,
                            wrong and y > 0,
                            wrong and f["A"] * (prices[m][k] - 1000) > 0,
                        )
                    )
            assert len(rows) == n
            assert tuple(map(sum, zip(*rows, strict=True))) == (
                down,
                up,
                *(early if stage == "initial" else late),
            )
