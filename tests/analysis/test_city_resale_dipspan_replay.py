"""Walk back each streak independently. Refit from original release dates and prices."""

from collections import defaultdict
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_dipmirror_replay import LAST as PARENT
from tests.analysis.test_city_resale_dipmirror_replay import SHA as PARENT_SHA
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

LAST = "city-resale-dipspan-20261216-v1.json"
SHA = "2fa46b2be02bc367e54cf830bcd1fe37b1d70aa1f0c50c3b143da666fc96ba83"


def turns(panel, fs):
    issues = [
        (s, w["origin"])
        for pair in zip(
            panel["initial"]["windows"], panel["revision"]["windows"], strict=True
        )
        for s, w in zip(("initial", "revision"), pair, strict=True)
    ]
    out = defaultdict(dict)
    for (s, t, k), calls in fs.items():
        h = sign(calls["R"])
        if not h:
            continue
        i = 2 * (ix(t) - ix("2011-10")) + int(s == "revision")
        assert issues[i] == (s, t)
        n = 0
        while i:
            i -= 1
            prev = fs.get((*issues[i], k))
            if not prev or sign(prev["R"]) != -h:
                break
            n += 1
        if n >= 2:
            out[s][t, k] = (h, n)
    return out


def mid(vals):
    ordered = sorted(vals)
    return (ordered[len(vals) // 2] + ordered[(len(vals) - 1) // 2]) / 2


def check_scores(windows, keys, s, fs, rows, q, truth):
    for a in "PBCD":
        v = []
        for t in windows:
            for k in keys:
                f = rows[t, k]["values"][a] if (t, k) in rows else fs[s, t, k]["R"]
                v.append((f, truth[t, k]))
        r = q["scores"][a]
        assert q["n"] == len(v)
        assert r["hits"] == sum(sign(f) == sign(y) for f, y in v)
        assert r["coverage"] == sum(bool(sign(f)) for f, y in v)
        assert r["mae"] == pytest.approx(
            fsum(abs(f - y) for f, y in v) / len(v), abs=1e-10
        )
    sample = [r for (t, _), r in rows.items() if t in windows]
    assert q["summary"]["n"] == len(sample)
    assert q["summary"]["wrong_delta"] == pytest.approx(
        sum(x["delta"]["P"] for x in sample if x["wrong"])
    )
    assert q["adverse"] == sum(r["adverse"] for r in sample)
    net = [sum(x["gain"]["P"] for x in sample if x["origin"] == t) for t in windows]
    assert q["drop24"] == min(
        [sum(net), *(sum(net[:i] + net[i + 24 :]) for i in range(len(net) - 23))]
    )
    assert q["phases"] == [sum(net[i::6]) for i in range(6)]


def check_fits(r, events, donors, dates, truth):
    h = r["h"]
    f = r["R"]
    for tag in ("fit", "pooled"):
        months = defaultdict(list)
        for (u, j), (side, n) in events.items():
            if (
                j not in donors
                or side != h
                or (tag == "fit" and (n < 12) != (r["span"] < 12))
            ):
                continue
            if dates[ix(u) + 6] <= r["issued"]:
                assert u < r["origin"]
                months[u].append(h * truth[u, j])
        m = mid([mid(v) for v in months.values()]) if len(months) >= 12 else None
        last = max(months, default=None)
        assert r[tag] == {
            "n": len(months),
            "end": last,
            "ready": dates[ix(last) + 6] if last else None,
            "value": m,
        }
        for a in "PBC" if tag == "fit" else "D":
            expected = f
            if m and m < 0 and a != "C":
                expected = -f * 0.5
            if m and 0 < m < abs(f) and a != "B":
                expected = h * m
            assert expected == r["values"][a]


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_dipspan():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    events = turns(panel, fs)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        for key in ("primary", "other48", "market16"):
            keys = g["groups"][key]
            donors = set(g["groups"]["market16" if key == "other48" else "other48"])
            q = doc["publication_proxy"][s][key]
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            assert len(rows) == len(q["ledger"])
            assert rows.keys() == {(t, k) for t, k in events[s] if k in keys}
            for (t, k), r in rows.items():
                assert (r["h"], r["span"]) == events[s][t, k]
                assert r["R"] == fs[s, t, k]["R"]
                assert r["issued"] == (t if s == "initial" else dates[ix(t) - 1])
                check_fits(r, events[s], donors, dates, truth)
                y = truth[t, k]
                assert r["wrong"] == (sign(y) != r["h"])
                for a, f in r["values"].items():
                    assert r["gain"][a] == int(sign(f) == sign(y)) - int(not r["wrong"])
                    assert r["delta"][a] == pytest.approx(
                        abs(y - f) - abs(y - r["R"]), abs=1e-8
                    )
                ticks = [2 * prices[ix(t) + j][k] + r["h"] for j in range(1, 7)]
                assert r["adverse"] == (
                    0
                    if sign(r["values"]["P"]) == r["h"]
                    else -r["h"] * sign(prod(ticks) - 2000**6)
                )
            windows = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            for tag, batch in (
                ("all", windows),
                ("recent", windows[-70:]),
                ("late", windows[-52:]),
            ):
                check_scores(batch, keys, s, fs, rows, q[tag], truth)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
