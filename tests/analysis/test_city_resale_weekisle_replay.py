"""Independently replay both price cohorts and peer turnover voting."""

import pytest

from tests.analysis.test_city_resale_baseweek_replay import archive, decisions
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_mtdpace_replay import checks, reports
from tests.analysis.test_city_resale_weekshift_replay import LAST as PARENT
from tests.analysis.test_city_resale_weekshift_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_weekshift_replay import verify

LAST = "city-resale-weekisle-20261216-v1.json"
SHA = "9f2e0cea82be405dd499b50eb40acdf2730d1c712fe1887d14add683a14df6f4"


def flags(k, h, calls, book):
    others = [j for j in book if j != k]
    pivot = len(others) // 2
    alone = sum(calls[j] * h < 0 for j in others) > pivot
    a, b = book[k]
    lower = upper = 0
    for j in others:
        diff = [(x - y) * h for x, y in zip(book[k], book[j], strict=True)]
        lower += max(diff) < -1
        upper += min(diff) > 1
    return {
        "n": len(book),
        "minority": alone,
        "rates": [a, b],
        "ahead": upper,
        "behind": lower,
        "actions": "".join(
            arm
            for arm, ok in zip(
                "PBCD",
                [
                    alone and lower > pivot,
                    alone,
                    lower > pivot,
                    alone and upper > pivot,
                ],
                strict=True,
            )
            if ok
        ),
    }


def grid(moves, g, labels, q):
    for tag, s in q["signal"].items():
        for key in ["grid", "volume_grid"]:
            entries = {v: [] for v in ("00", "01", "10", "11")}
            for w in g["windows"][19:]:
                t = w["origin"]
                for k, r in moves.get(t, {}).items():
                    if k not in g["groups"][tag] or (
                        key == "volume_grid" and "n" not in r
                    ):
                        continue
                    f = w["cities"][k]["forecast_pct"]["A"]
                    entries[str(int(r["fixed"])) + str(int(r["external"]))].append(
                        f * labels[t, k]
                    )
            for bin_id, values in entries.items():
                ref = s[key][bin_id]
                assert (ref["n"], ref["rescued"], ref["harmed"]) == (
                    len(values),
                    sum(v < 0 for v in values),
                    sum(v > 0 for v in values),
                )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_isle():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    index = reports(doc, lambda name: load(name, doc["inputs"][name]))
    info = archive(index)
    groups = verify(index, checks(index), info)
    book = {}
    cities = set()
    for c, (_, _, _, rows) in index.items():
        cities.update(rows)
        book[c] = {
            k: [r[2], r[0][1]]
            for k, r in rows.items()
            if r[0][0] > 0
            and groups.get(c, {}).get("facts", {}).get(k, {}).get("revised")
        }
    assert book == doc["book"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for lag, q in [(0, z), (7, z["delayed"])]:
            moves = decisions(index, info, g, dates, prices, lag)
            for i, w in enumerate(g["windows"]):
                t = w["origin"]
                calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
                for k, r in moves.get(t, {}).items():
                    c = r["code"]
                    entry = moves[t][k] = {"code": c, "actions": ""}
                    h = 1 if calls[k] > 0 else -1
                    if i >= 19:
                        entry["fixed"] = (
                            sum(calls[j] * h < 0 for j in cities if j != k) >= 5
                        )
                        entry["external"] = (
                            sum(calls[j] * h < 0 for j in calls if j not in cities)
                            >= 30
                        )
                    if k in book.get(c, {}) and len(book[c]) > 2:
                        entry.update(flags(k, h, calls, book[c]))
            assert moves == q["rows"]
            grid(moves, g, labels, q)
            verify_stats(q, g, labels, moves)
            if not lag:
                verify_loss(q, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
