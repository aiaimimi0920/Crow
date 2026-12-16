"""Second implementation: address each archived quote by month and publication slot."""

from math import fsum

import pytest

from tests.analysis.test_city_resale_gtv_replay import LAST as PARENT
from tests.analysis.test_city_resale_gtv_replay import (
    REG_SHA,
    REGISTER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    registrations,
    sheet,
    sign,
    verify_stats,
)
from tests.analysis.test_city_resale_gtv_replay import SHA as PARENT_SHA

LAST = "city-resale-gtvearly-20261216-v1.json"
SHA = "b7cd9973c31e397da4526b4bca9d0067581d4d6e45406a2ce093317ec4bbdeef"


def archives(doc):
    bj = registrations(load(REGISTER, REG_SHA))
    sources = {"北京": {ix(t): r["units"] for t, r in bj.items()}, "深圳": {}}
    file = "city-resale-demandline-20261215-v1.json"
    old = load(file, doc["inputs"][file])["publication_proxy"]["initial"]["windows"]
    for w in old:
        if "深圳" not in w["cities"]:
            continue
        t = w["origin"]
        values = w["cities"]["深圳"]["volume"]["volumes"][:2]
        for j, r in enumerate(values, 1):
            if r:
                assert ix(r["month"]) + j == ix(t) and r["last"] < t
        sources["深圳"][ix(t)] = [[r["low"], r["high"]] if r else None for r in values]
    return sources


def info(data, at, m):
    def total(end):
        lows = []
        highs = []
        for x in range(end - 2, end + 1):
            rows = [data[x + j][j - 1] for j in (1, 2) if x + j in data and x + j <= at]
            if not rows or rows[-1] is None:
                return None
            lows.append(min(r[0] for r in rows if r))
            highs.append(max(r[1] for r in rows if r))
        return [sum(lows), sum(highs)]

    a, b, c = [total(m - j) for j in (0, 12, 24)]
    if not a or not b:
        return None

    def compare(other):
        return 1 if min(a) > max(other) else -1 if max(a) < min(other) else 0

    x, y = compare(b), compare(c) if c else None
    return {
        "month": f"{m // 12:04d}-{m % 12 + 1:02d}",
        "now": a,
        "prior": b,
        "base": c,
        "one": x,
        "two": y,
        "both": y if x == y else 0,
    }


def events(g, book, filings, lag):
    result = {}
    dates = {ix(w["origin"]): w["origin"] for w in g["windows"]}
    for k, data in book.items():
        for m in range(min(data) - 1, max(data)):
            for gap in (1, 2):
                at = m + gap
                if at + lag not in dates:
                    continue
                r = info(data, at, m)
                if not r:
                    continue
                t = dates[at + lag]
                if gap == 1:
                    result.setdefault(t, {}).setdefault(k, {})["rolling"] = r
                if (m + 1) % 3 == 0:
                    result.setdefault(t, {}).setdefault(k, {})["early"] = r
                    q = str(m // 12) + "Q" + str((m % 12 + 1) // 3)
                    if q in filings:
                        late = next(
                            w["origin"]
                            for w in g["windows"]
                            if w["issued_on"] > filings[q]["listed"][:10]
                        )
                        if late >= t:
                            result.setdefault(late, {}).setdefault(k, {})["late"] = r
                break
    return result


def compare(g, z, ev, labels):
    assert z["events"] == ev
    moves = {}
    for k, rec in z["local"].items():
        pairs = {}
        half = []
        flip = []
        for w in g["windows"]:
            t = w["origin"]
            e = ev.get(t, {}).get(k, {})
            if not e:
                continue
            x = w["cities"][k]["forecast_pct"]["A"]
            y = labels[t, k]
            flags = ""
            for arm, slot, field in (
                ("P", "early", "both"),
                ("B", "early", "one"),
                ("C", "late", "both"),
                ("D", "rolling", "both"),
            ):
                if slot not in e:
                    continue
                q = e[slot]
                active = x * q[field] < 0
                if active:
                    flags += arm
                if arm != "D":
                    p = pairs.setdefault(q["month"], {"one": q["one"], "two": q["two"]})
                    p[slot] = t
                    p[arm] = -sign(x * y) if active else 0
                elif active:
                    half.append(abs(x / 2 - y) - abs(x - y))
                    flip.append(abs(-x / 2 - y) - abs(x - y))
            if flags:
                moves.setdefault(t, {})[k] = {"actions": flags}
        assert pairs == rec["quarters"]
        shared = [r for r in pairs.values() if r["two"] is not None and "C" in r]
        assert len(shared) == rec["matched"]
        assert {a: sum(r[a] for r in shared) for a in "PBC"} == rec["timing"]
        assert len(half) == rec["rolling_n"]
        assert fsum(half) == pytest.approx(rec["half_sum"])
        assert fsum(flip) == pytest.approx(rec["flip_sum"])
    assert moves == z["rows"]
    verify_stats(z, g, labels, moves)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_gtvearly():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    book = archives(doc)
    filings = sheet(doc)["quarters"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        current = doc["publication_proxy"][stage]
        for lag, z in ((0, current), (1, current["delay"])):
            compare(g, z, events(g, book, filings, lag), labels)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
