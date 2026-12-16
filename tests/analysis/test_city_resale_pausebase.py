"""Check source columns and reconstruct pause effects independently."""

import json
import os
from decimal import Decimal
from hashlib import sha256
from math import fsum, prod
from pathlib import Path

import pytest

from scripts.analysis.city_resale_pausebase import chained, confirmed, evidence, fixed
from scripts.analysis.run_city_resale_pausebase import FACTS, FACTS_SHA, OUTPUT_ROOT
from tests.analysis import test_city_resale_askwindow as audit
from tests.analysis import test_city_resale_flowedge as parent
from tests.analysis.test_city_resale_askcredit_replay import ix, sign


def test_precision_and_reset():
    assert fixed([999, 1000, 1001, 1002], [1000] * 4) == [0, 0, 0, 1]
    assert chained([[1001, 1000, 999, 1000], [1000, 1000, 999, 1001]]) == [0, 0, -1, 0]
    assert confirmed([-1, -1, 0, -1]) == -1
    assert not confirmed([-1, 0, 1, 1])
    series = {}
    for i in range(7):
        r = {
            "resale": [1000 if i in (0, 2) else 1003] * 4,
            "new": [1000] * 4,
            "fixed": [1000 + i] * 4,
        }
        series[str(i)] = {"base": 2015 if i < 6 else 2020, "cities": {"武汉": r}}
    result = evidence(series)
    assert set(result) == {("5", "武汉"), ("6", "武汉")}
    assert result["5", "武汉"]["flat"] == "2"
    assert result["5", "武汉"]["signals"]["P"] == 1
    assert result["6", "武汉"]["signals"]["P"] == 0
    assert result["6", "武汉"]["signals"]["C"] == 1
    series["2"]["cities"]["武汉"]["new"][0] = 1001
    flags = evidence(series)["5", "武汉"]["signals"]
    assert flags["A"] == 1 and not flags["P"]


def read_series():
    raw = (OUTPUT_ROOT / FACTS).read_bytes()
    assert sha256(raw).hexdigest() == FACTS_SHA
    return json.loads(raw)["series"]


@pytest.mark.skipif(
    not os.getenv("CROW_PAUSE_CACHE"), reason="needs archived NBS pages"
)
def test_independent_tables():
    from bs4 import BeautifulSoup

    from src.analysis.six_month.contracts import HOLDOUT_CITIES

    cache = Path(os.environ["CROW_PAUSE_CACHE"])
    series = read_series()
    for m, info in series.items():
        raw = (cache / (m + ".html")).read_bytes()
        assert sha256(raw).hexdigest() == info["sha256"]
        tables = BeautifulSoup(raw.decode("utf8"), "html.parser").find_all("table")
        assert len(tables) == 12
        cities = info["cities"]
        assert len(cities) == 68 and not cities.keys() & HOLDOUT_CITIES
        for offset in (0, 6):

            def rows(indices, width, offset=offset, tables=tables, cities=cities):
                for i in indices:
                    for tr in tables[i + offset].find_all("tr"):
                        cells = tr.find_all(["td", "th"])
                        if len(cells) == width:
                            for j in range(0, width, 4 if width == 8 else 10):
                                city = "".join(cells[j].get_text().split())
                                if city in cities:
                                    yield (
                                        city,
                                        [
                                            None
                                            if c.get_text(strip=True) == "--"
                                            else round(
                                                float(c.get_text(strip=True)) * 10
                                            )
                                            for c in cells[
                                                j + 1 : j + (4 if width == 8 else 10)
                                            ]
                                        ],
                                    )

            for i, key in enumerate(("new", "resale")):
                whole = dict(rows([i], 8))
                part = dict(rows([2 + 2 * i, 3 + 2 * i], 10))
                for k, v in cities.items():
                    assert v[key] == [whole[k][0], part[k][0], part[k][3], part[k][6]]
                    if i:
                        assert v["fixed"] == [
                            whole[k][2],
                            part[k][2],
                            part[k][5],
                            part[k][8],
                        ]
    feb = series["2020-02"]["cities"]
    assert sum(v["resale"] == [1000] * 4 for v in feb.values()) == 25
    assert sum(v["resale"] == v["new"] == [1000] * 4 for v in feb.values()) == 17
    assert series["2020-01"]["cities"]["锦州"]["resale"][-1] is None


LAST = "city-resale-pausebase-20261217-v1.json"
SHA = "9c7cf6332fa4f8118f6b4dfa044b881b509a192f3ae76a8084d78bf9c3734961"


def confirm(v):
    return v[0] if sorted(v[1:])[1] == v[0] else 0


def independently(series):
    seq = list(series)
    result = {}
    for i, m in enumerate(seq):
        for k, r in series[m]["cities"].items():
            f = next(
                (
                    j
                    for j in range(i, max(i - 13, -1), -1)
                    if series[seq[j]]["cities"][k]["resale"] == [1000] * 4
                ),
                None,
            )
            if f is None or i - f < 3:
                continue
            start = series[seq[f]]
            old = start["cities"][k]
            joint = old["new"] == [1000] * 4
            same = start["base"] == series[m]["base"]
            levels = []
            trend = []
            for j in range(4):
                change = r["fixed"][j] - old["fixed"][j]
                levels.append(sign(change) if same and abs(change) >= 2 else 0)
                ticks = [
                    series[seq[n]]["cities"][k]["resale"][j]
                    for n in range(f + 1, i + 1)
                ]
                low, high = [
                    prod(Decimal(x) + Decimal(h) for x in ticks)
                    for h in ("-0.5", "0.5")
                ]
                trend.append(
                    int(low > 1000 ** len(ticks)) - int(high < 1000 ** len(ticks))
                )
            a = confirm(levels)
            p = a if joint else 0
            c = confirm(trend) if joint else 0
            flags = {
                "P": p,
                "H": p,
                "A": a,
                "B": levels[0] if joint else 0,
                "C": c,
                "D": p if p == c else 0,
            }
            result[ix(m), k] = seq[f], flags, joint and same
    return result


def verify(q, seq, values, truth, info, lag):
    events = {}
    seen = set()
    for (t, k), v in sorted(values.items()):
        if (ix(t) - lag, k) not in info:
            continue
        f, flags, eligible = info[ix(t) - lag, k]
        moves = {a for a, d in flags.items() if sign(v["joint"]) * d < 0}
        if "P" in moves and (f, k) not in seen:
            moves.add("E")
            seen.add((f, k))
        events[t, k] = f, moves, eligible
    assert len(q["ledger"]) == len(events)
    assert {(r["origin"], r["city"]) for r in q["ledger"]} == events.keys()
    for r in q["ledger"]:
        key = r["origin"], r["city"]
        assert (r["flat"], set(r["moves"])) == events[key][:2]
        assert r["base"] == values[key]["joint"]
        assert r["target"] == pytest.approx(truth[key], abs=1e-10)
    for tag, months in (("all", seq), ("recent", seq[-70:])):
        z = q[tag]
        base = {j: v["joint"] for j, v in values.items() if j[0] >= months[0]}
        assert len(base) == z["n"]
        for arm, score in z["arms"].items():
            moves = {j for j in events.keys() & base.keys() if arm in events[j][1]}
            changed = {
                **base,
                **{j: base[j] / (2 if arm == "H" else -2) for j in moves},
            }
            assert score["moves"] == len(moves)
            assert score["hits"] == sum(
                sign(x) == sign(truth[j]) for j, x in changed.items()
            )
            assert score["coverage"] == sum(sign(x) != 0 for x in changed.values())
            assert score["mae"] == pytest.approx(
                fsum(abs(truth[j] - x) for j, x in changed.items()) / len(base),
                abs=1e-10,
            )
            gains = {
                j: 0 if arm == "H" else -sign(base[j]) * sign(truth[j]) for j in moves
            }
            assert score["net"] == sum(gains.values())
            assert score["delayed_net"] == (score["net"] if lag == 2 else 0)
            if arm != "P":
                continue
            assert z["drop_flat"] == min(
                sum(n for j, n in gains.items() if events[j][0] != f)
                for f in {events[j][0] for j in gains} | {None}
            )
            expected = 0
            for j in moves:
                peers = [
                    k
                    for k in events.keys() & base.keys()
                    if k[0] == j[0] and events[k][2] and sign(base[k]) == sign(base[j])
                ]
                expected -= (
                    sign(base[j]) * sum(sign(truth[k]) for k in peers) / len(peers)
                )
            assert z["random_net"] == pytest.approx(expected)


@pytest.mark.skipif(
    not (audit.OUTPUT / LAST).exists(), reason="requires sealed receipt"
)
def test_full_panel():
    doc = audit.load(LAST, SHA)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert doc["inputs"][parent.LAST] == parent.SHA
    info = independently(read_series())

    def read(name):
        return audit.load(name, doc["inputs"][name])["publication_proxy"]

    panel, dates, prices = audit.context(doc)
    _, fs = audit.plans(panel, read(audit.LAYER))
    base, mirror, span, prior = map(
        read, (audit.BASE, audit.MIRROR, audit.SPAN, audit.JOINT)
    )
    for s, g in panel.items():
        truth = audit.outcomes(s, g, prices, dates)
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        for group in audit.GROUPS:
            keys = g["groups"][group]
            seq = list(issued) if group == "primary" else list(issued)[19:]
            values = audit.cap_values(keys, seq, s, group, fs, mirror, span)
            audit.references(values, base[s][group], {"fold": "D"})
            audit.verify_ledger(
                prior[s][group], seq, keys, issued, values, truth, audit.calendar()
            )
            verify(
                doc["publication_proxy"][s][group],
                seq,
                values,
                truth,
                info,
                2 if s == "initial" else 1,
            )
