"""Recover probabilities from complete historical prefixes rather than online counters."""

from collections import Counter, defaultdict
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine
from tests.analysis.test_city_resale_bearvintage_replay import check_scores
from tests.analysis.test_city_resale_rollbridge_replay import LAST as PARENT
from tests.analysis.test_city_resale_rollbridge_replay import SHA as PARENT_SHA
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

LAST = "city-resale-rollpath-20261216-v1.json"
SHA = "be4931d9bb3be54f6bb1e8383982d554f339abbca793fb82df9433c18158cad1"


def forecast(fast, slow, x):
    # Integer mass units so exact ties stay ties even after the mixture.
    d = x[0]

    def units(counts):
        base = [counts[d, j] for j in range(4)]
        return [counts[x, j] * sum(base) + 6 * b for j, b in enumerate(base)]

    a, b, c, e = units(slow)
    if not (a + b and c + e):
        return None
    n, _, h, _ = units(fast)
    left = e * h * (a + b) + b * n * (c + e)
    denom = (n + h) * (a + b) * (c + e)
    tests = [2 * left > denom, b + e > a + c, h > n, x[2] and x[3]]
    return "".join(j for j, v in zip("PBCD", tests, strict=True) if v), [
        left / denom,
        (b + e) / (a + b + c + e),
        h / (n + h),
        (c + e) / (a + b + c + e),
    ]


def reconstruct(g, s, fs, donors, keys, prices, dates, truth):
    seq = g["windows"][19:]
    past = []
    out = {}
    for i, w in enumerate(seq):
        t = w["origin"]
        m = ix(t) - (2 if s == "initial" else 1)
        assert (
            m == ix(w["reference_month"])
            and dates[m - 1] < dates[m] <= w["issued_on"] < dates[m + 1]
        )
        mature = [(u, z) for u, z in past if ix(u) + 6 < m]
        assert all(
            dates[ix(u) + j] < w["issued_on"] for u, z in mature for j in range(1, 7)
        )
        fast = Counter(
            (key, 2 * f) for _, z in past for x, f, _ in z for key in (x, x[0])
        )
        slow = Counter(
            (key, 2 * f + y) for _, z in mature for x, f, y in z for key in (x, x[0])
        )
        batch = []
        for k in donors + keys:
            a = fs[s, t, k]["R"]
            d = sign(a)
            if not d:
                continue
            peers = [j for j in donors if j != k]
            x = (
                d,
                sign(fs[s, t, k]["J"]) == -d,
                sign(prices[m][k] - 1000) == -d,
                sign(prices[m][k] * prices[m - 1][k] - 1000**2) == -d,
                sum((prices[m][j] - 1000) * d < 0 for j in peers) > len(peers) / 2,
            )
            f = (
                None
                if i + 1 == len(seq)
                else int(sign(fs[s, seq[i + 1]["origin"], k]["R"]) == -d)
            )
            if k in donors:
                batch.append((x, f, int(d * truth[t, k] < 0)))
                continue
            if len(mature) < 12:
                continue
            v = forecast(fast, slow, x)
            if v is not None:
                out[t, k] = (
                    list(x),
                    v,
                    f,
                    mature[-1][0],
                    len(mature),
                    w["issued_on"],
                    m,
                )
        assert batch
        past.append((t, batch))
    return out


def check_stats(v, rows):
    q = v["study"]
    known = [r for r in rows if r["next"] is not None]
    assert len(known) == q["known"] and len(rows) == q["n"]
    for a, b, i, j in (("f", known, 2, "next"), ("w", rows, 0, "net")):
        for col in range(2):
            assert q[a][col] == pytest.approx(
                fsum((r["p"][i + col] - (r[j] > 0)) ** 2 for r in b) / len(b), abs=1e-13
            )

    def verify(z, data):
        assert z == pytest.approx(
            [
                len(data),
                sum(r["net"] > 0 for r in data),
                sum(r["net"] for r in data),
                fsum(r["half"] for r in data),
            ]
        )

    for a, b in ("PB", "BP"):
        verify(
            q["only"][a],
            [r for r in rows if a in r["actions"] and b not in r["actions"]],
        )
    for name, f in (("unknown", None), ("turned", 1), ("held", 0)):
        for a in ("all", *"PBCD"):
            verify(
                q[name][a],
                [
                    r
                    for r in rows
                    if r["next"] == f and (a == "all" or a in r["actions"])
                ],
            )
    for a in "PBCD":
        z = v["audit"][a]
        selected = [r for r in rows if a in r["actions"]]
        assert z["n"] == len(selected)
        assert z["net"] == sum(r["net"] for r in selected)
        assert z["adverse"] == sum(r["adverse"] for r in selected)
        assert z["drop_city"] == min(
            [z["net"]]
            + [
                sum(r["net"] for r in selected if r["city"] != k)
                for k in {r["city"] for r in selected}
            ]
        )
        assert z["drop_six"] == min(
            [z["net"]]
            + [
                sum(
                    r["net"]
                    for r in selected
                    if not start <= ix(r["origin"]) < start + 6
                )
                for start in range(ix("2011-05"), ix("2026-05"))
            ]
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_rollpath():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    pairs = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        pool = sorted(g["groups"]["other48"])
        for group in GROUPS:
            keys = g["groups"][group]
            q = results[s][group]
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            folds = [pool[j::3] for j in range(3)] if group == "other48" else [keys]
            expected = {}
            for fold in folds:
                expected.update(
                    reconstruct(
                        g,
                        s,
                        fs,
                        [k for k in pool if k not in fold],
                        fold,
                        prices,
                        dates,
                        truth,
                    )
                )
            assert len(rows) == len(q["ledger"]) and rows.keys() == expected.keys()
            for (t, k), r in rows.items():
                x, (flags, p), f, u, n, day, m = expected[t, k]
                assert (
                    r["state"],
                    r["actions"],
                    r["next"],
                    r["last"],
                    r["months"],
                    r["issued"],
                    ix(r["month"]),
                ) == (x, flags, f, u, n, day, m)
                assert r["p"] == p and r["stage"] == s
                a = fs[s, t, k]["R"]
                assert r["R"] == a and r["h"] == sign(a)
                y = truth[t, k]
                assert r["net"] == -sign(y) * sign(a)
                assert r["adverse"] == -sign(a) * sign(
                    prod(2 * prices[ix(t) + j][k] + sign(a) for j in range(1, 7))
                    - 2000**6
                )
                assert r["half"] == pytest.approx(
                    abs(a / 2 - y) - abs(a - y), abs=1e-10
                )
            pairs[group].extend(rows.values())
            seq = [w["origin"] for w in g["windows"]]
            for tag, n in (
                ("all", 175 if group == "primary" else 156),
                ("recent", 70),
                ("late", 52),
            ):
                check_scores(q[tag], keys, seq[-n:], fs, s, truth, rows)
                check_stats(q[tag], [r for (t, k), r in rows.items() if t >= seq[-n]])
    for group, z in pairs.items():
        for g in results.values():
            assert g[group]["paired"] == combine(z)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
