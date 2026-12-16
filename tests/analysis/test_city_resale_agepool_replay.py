"""Reconstruct peer cohorts and non-overlapping histories without using the runner."""

from collections import defaultdict
from math import fsum
from random import Random
from statistics import median

import pytest

from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_orderbend_replay import LAST as PARENT
from tests.analysis.test_city_resale_orderbend_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-agepool-20261216-v1.json"
SHA = "26b02bdc7f4b38087561a9510e867cc45297223d29fea30a4474a70f8b716f29"


def reconstruct(stage, g, fs, truth, dates, keys, donors):
    windows = g["windows"]
    groups = {}
    samples = defaultdict(dict)
    for i, w in enumerate(windows):
        t = w["origin"]
        rows = defaultdict(list)
        if not set(donors) <= w["cities"].keys():
            continue
        u = windows[i - 1]["origin"]
        for k in set(donors) | set(keys):
            d = sign(fs[stage, t, k]["R"])
            old = sign(fs.get((stage, u, k), {"R": 0})["R"])
            if not d or not old:
                continue
            count = sum(sign(fs[stage, t, j]["R"]) == d for j in donors)
            group = "_".join(
                (
                    "up" if d == 1 else "down",
                    "stay" if old == d else "turn",
                    "with" if count > len(donors) / 2 else "other",
                )
            )
            groups[t, k] = group
            if k in donors:
                rows[group].append(truth[t, k])
        for group, values in rows.items():
            if len(values) >= 3:
                samples[group][t] = median(values)
    book = {}
    for w in windows:
        t = w["origin"]
        if keys[0] not in w["cities"]:
            continue
        values = {}
        selected = {}
        for k in keys:
            tag = groups.get((t, k))
            if tag and tag not in selected:
                end = ix(w["reference_month"]) - 1
                used = []
                for u, y in sorted(samples[tag].items(), reverse=True):
                    if ix(u) + 6 <= end:
                        assert (
                            max(dates[m] for m in range(ix(u) + 1, ix(u) + 7))
                            < w["issued_on"]
                        )
                        used.append([u, y])
                        end = ix(u)
                selected[tag] = {
                    "rows": used,
                    "value": median(row[1] for row in used) if len(used) >= 3 else None,
                }
            h = selected[tag]["value"] if tag else None
            r = fs[stage, t, k]["R"]
            p = b = c = d = r
            if h is not None:
                if sign(h) == sign(r):
                    c = b = (h + r) / 2
                else:
                    d = b = r / 2
                    if h:
                        c = p = -r / 2
                    else:
                        c = b
            values[k] = [tag, p, b, c, d]
        book[t] = {"groups": selected, "cities": values}
    return book


def check_interval(deltas, band):
    rng = Random(20261216)
    n = len(deltas)
    cache = {}
    for width in (12, n % 12):
        for start in range(n):
            cache[start, width] = fsum(deltas[(start + j) % n] for j in range(width))
    draws = sorted(
        fsum(cache[rng.randrange(n), min(12, n - j)] for j in range(0, n, 12)) / n
        for _ in range(4000)
    )
    assert band == pytest.approx([draws[99], draws[-101]], abs=1e-9)


def check_report(v, seq, keys, stage, fs, truth, book):
    records = []
    counts = {"stay": [0, 0, 0], "turn": [0, 0, 0]}
    hits = []
    delta = []
    for t in seq:
        diff = 0
        losses = []
        for k in keys:
            tag, p, b, c, d = book[t]["cities"][k]
            f = {**fs[stage, t, k], "P": p, "B": b, "C": c, "D": d}
            y = truth[t, k]
            r = f["R"]
            records.append((f, y))
            change = int(sign(y) == sign(p)) - int(sign(y) == sign(r))
            diff += change
            losses.append(abs(b - y) - abs(r - y))
            if tag and book[t]["groups"][tag]["value"] is not None:
                totals = counts[tag.split("_")[1]]
                totals[0] += 1
                totals[1] += int(r != p)
                totals[2] += change
        hits.append(diff)
        delta.append(fsum(losses) / len(keys))
    assert v["age"] == counts
    assert v["drop_six"] == min(
        sum(hits[:i] + hits[i + 6 :]) for i in range(len(seq) - 5)
    )
    check_interval(delta, v["band"])
    assert len(records) == v["n"]
    for a in "JRPBCD":
        q = v["scores"][a]
        assert q["hits"] == sum(sign(f[a]) == sign(y) for f, y in records)
        assert q["coverage"] == sum(sign(f[a]) != 0 for f, y in records)
        assert q["mae"] == pytest.approx(
            fsum(abs(f[a] - y) for f, y in records) / len(records), abs=1e-9
        )
        assert q["wrong_loss"] == pytest.approx(
            fsum(abs(f[a] - y) for f, y in records if sign(f["R"]) != sign(y)), abs=1e-8
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_agepool():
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
            assert set(donors).isdisjoint(keys + g["groups"]["primary"])
            book = reconstruct(s, g, fs, truth, dates, keys, donors)
            q = z[group]
            assert book.keys() == q["book"].keys()
            for t, rec in book.items():
                assert q["book"][t] == rec
            for tag, seq in (
                ("all", list(book)),
                ("recent", list(book)[-70:]),
                ("late", list(book)[-52:]),
            ):
                check_report(q[tag], seq, keys, s, fs, truth, book)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
