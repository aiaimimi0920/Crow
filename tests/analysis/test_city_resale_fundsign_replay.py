"""Reconstruct registration envelopes and verify selection against exhaustive subsets."""

from collections import Counter, defaultdict
from datetime import date, timedelta

import pytest

from tests.analysis.test_city_resale_bjfunding_source import sources
from tests.analysis.test_city_resale_bjhalf_replay import articles, contrast, durations
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_fundbrake_replay import BJ, tally
from tests.analysis.test_city_resale_fundbrake_replay import LAST as PARENT
from tests.analysis.test_city_resale_fundbrake_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-fundsign-20261216-v1.json"
SHA = "cfe489476bda1fa99d66293d5b6c5c7760e2724bd0b2f2fd0a4b6dbfea382b7c"


def registrations(doc):
    more = articles(doc)
    name = "city-resale-demandline-20261215-v1.json"
    old = load(name, doc["inputs"][name])["publication_proxy"]["initial"]["windows"]
    book = {}
    for w in old:
        t = w["origin"]
        assert t == w["issued_on"]
        pair = []
        m = ix(t) - 1
        for j, r in enumerate(w["cities"][BJ]["volume"]["volumes"][:2]):
            values = []
            if r:
                assert ix(r["month"]) == m - j and r["last"] < t
                values.extend([r["low"], r["high"]])
            for q in more:
                if (
                    q["published"] < t
                    and ix(q["month"]) == m - j
                    and q["role"] != "half"
                ):
                    if q["role"] != "full":
                        values = []
                        break
                    values.append(int(q["units"]))
            pair.append([min(values), max(values)] if values else None)
        x, y = pair
        votes = (
            contrast(x, durations(m)[2], y, durations(m - 1)[2]) if x and y else None
        )
        level = 0
        if t[:7] >= "2012-08" and x:
            level = 1 if min(x) > 15000 else -1 if max(x) < 10000 else 0
        book[t] = {
            "units": pair,
            "level": level,
            "daily": votes,
            "change": votes[0] if votes and len(set(votes)) == 1 else 0,
        }
    assert doc["registrations"] == book
    return book


def check(z, book, g, labels, lag):
    moves = {}
    stats = defaultdict(list)
    cells = defaultdict(lambda: defaultdict(list))
    news = [
        (date.fromisoformat(r["published"]) + timedelta(days=lag), r["speed"][0])
        for r in sources().values()
        if "speed" in r
    ]
    start = date.min
    for w in g["windows"]:
        t = w["origin"]
        at = date.fromisoformat(w["issued_on"])
        votes = {s for d, s in news if start <= d < at}
        start = at
        s = votes.pop() if len(votes) == 1 else 0
        f = w["cities"][BJ]["forecast_pct"]["A"]
        if not f:
            continue
        r = book[t]
        v = r["change"]
        y = labels[t, BJ]
        diff = (int(f * y < 0) - int(f * y > 0), abs(y + f / 2) - abs(y - f))
        part = None
        actions = set()
        if s * f < 0:
            part = (
                "missing"
                if None in r["units"]
                else "unclear"
                if not v
                else "agree"
                if v * f < 0
                else "opposite"
            )
            stats["speed", part].append(diff)
            if part == "agree":
                actions.add("P")
            if part == "opposite":
                actions.add("D")
            if r["level"] * f < 0:
                actions.add("B")
        if v * f < 0:
            actions.add("C")
            stats["registrations", "press" if s else "absent"].append(diff)
            for k, yr in (("same_year", t[:4]), ("all", "")):
                cells[k][yr, v].append((s == v, diff[0]))
        if actions or part:
            moves[t] = {
                BJ: {
                    "partition": part,
                    "actions": "".join(a for a in "PBCD" if a in actions),
                    "speed": s,
                }
            }
            targets = set(range(ix(t) + 1, ix(t) + 7))
            if targets.isdisjoint(range(ix("2017-02"), ix("2018-07"))):
                for a in actions:
                    stats["purged", a].append(diff)
    assert moves == z["rows"]
    for k, names in (
        ("speed", ("agree", "opposite", "missing", "unclear")),
        ("registrations", ("press", "absent")),
        ("purged", "PBCD"),
    ):
        for name in names:
            assert z[k][name] == pytest.approx(tally(stats[k, name]), abs=1e-8)
    for k, parts in cells.items():
        hist = Counter({0: 1})
        score = 0
        for rows in parts.values():
            score += sum(n for chosen, n in rows if chosen)
            needed = sum(chosen for chosen, n in rows)
            # Enumerate subsets by their size and total, not by their member IDs.
            paths = [hist] + [Counter() for _ in range(needed)]
            for _, value in rows:
                for j in range(needed, 0, -1):
                    for x, count in paths[j - 1].items():
                        paths[j][x + value] += count
            hist = paths[needed]
        assert z["comparison"][k] == {
            "dist": {str(x): n for x, n in hist.items()},
            "total": sum(hist.values()),
            "at_least": sum(n for x, n in hist.items() if x >= score),
        }
    verify_stats(z, g, labels, moves)
    if not lag:
        verify_loss(z, g, labels, moves)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_registration_match():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    book = registrations(doc)
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        check(z, book, g, labels, 0)
        check(z["delay"], book, g, labels, 7)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
