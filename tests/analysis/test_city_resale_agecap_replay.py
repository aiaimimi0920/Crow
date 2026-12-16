"""Use an independent donor history, then partition signed changes by size and age."""

from collections import defaultdict
from math import fsum

import pytest

from tests.analysis.test_city_resale_agepool_replay import LAST as PARENT
from tests.analysis.test_city_resale_agepool_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_agepool_replay import check_interval, reconstruct
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-agecap-20261216-v1.json"
SHA = "56ccff528fb59216087a92e98a5bb9caca3edfbcc504152b8a01bd968d2095dc"


def compare(result, seq, keys, book, fs, stage, truth):
    diffs = defaultdict(list)
    stats = defaultdict(list)
    for t in seq:
        for k in keys:
            y = truth[t, k]
            f = fs[stage, t, k]
            r = f["R"]
            tag, _, b, _, d = book[t]["cities"][k]
            h = book[t]["groups"][tag]["value"] if tag else None
            shrink = h is not None and sign(r) * h < abs(r)
            forecasts = {a: r for a in "RPUHTS"}
            forecasts.update(J=f["J"], B=b, D=d)
            if shrink:
                forecasts["H"] = r / 2
                forecasts["P"] = forecasts["T" if "turn" in tag else "S"] = b
            else:
                forecasts["U"] = b
            for a, x in forecasts.items():
                if a != "J":
                    assert sign(x) == sign(r)
                stats[a].append(
                    (
                        abs(x - y),
                        sign(y) == sign(x),
                        x != r,
                        sign(y) != sign(r),
                        sign(x) != 0,
                    )
                )
            diffs[k].append(abs(forecasts["P"] - y) - abs(r - y))
    assert set(result["scores"]) == stats.keys()
    for a, rows in stats.items():
        v = result["scores"][a]
        assert len(rows) == result["n"]
        assert v["mae"] == pytest.approx(
            fsum(row[0] for row in rows) / len(rows), abs=1e-10
        )
        assert v["wrong_loss"] == pytest.approx(
            fsum(row[0] for row in rows if row[3]), abs=1e-9
        )
        assert (v["hits"], v["actions"], v["coverage"]) == tuple(
            sum(row[i] for row in rows) for i in (1, 2, 4)
        )
    m = [fsum(row) / len(keys) for row in zip(*diffs.values(), strict=True)]
    check_interval(m, result["band"])
    check = max(fsum(m[:i] + m[i + 6 :]) / (len(m) - 6) for i in range(len(m) - 5))
    assert check == pytest.approx(result["drop_six"], abs=1e-10)
    by_city = {k: fsum(diffs[k]) / len(seq) for k in keys}
    worst = max(
        fsum(by_city[j] for j in keys if j != k) / (len(keys) - 1) for k in keys
    )
    assert worst == pytest.approx(result["drop_city"], abs=1e-10)
    s = result["scores"]
    return (
        max(worst, check) < 0
        and s["P"]["mae"] < min(s["R"]["mae"], s["H"]["mae"])
        and s["P"]["wrong_loss"] <= s["R"]["wrong_loss"]
    )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_agecap():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        z = doc["publication_proxy"][s]
        for group in ("primary", "other48", "market16"):
            keys = g["groups"][group]
            donors = g["groups"]["market16" if group == "other48" else "other48"]
            book = reconstruct(s, g, fs, truth, dates, keys, donors)
            ok = {}
            for tag, seq in (
                ("all", list(book)),
                ("recent", list(book)[-70:]),
                ("late", list(book)[-52:]),
            ):
                ok[tag] = compare(z[group][tag], seq, keys, book, fs, s, truth)
            assert z["checks"][group] == (ok["all"] and ok["recent"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
