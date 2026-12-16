"""Independent original-page and full-denominator checks of the labour experiment."""

import csv
import json
import os
import re
from collections import defaultdict
from datetime import date, datetime
from hashlib import sha256
from math import fsum, prod
from pathlib import Path

import pytest

from tests.analysis.test_city_resale_synthcold_replay import LAST as PARENT
from tests.analysis.test_city_resale_synthcold_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_synthflow_replay import (
    BASE,
    MIRROR,
    SPAN,
    cap_values,
    check_scores,
    combine,
    references,
)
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

LAST = "city-resale-labor-20261216-v1.json"
SHA = "22ab1709c561332ba42525bef7b99c88b68dd100e92cba98c844917b25094739"
CSV = "docs/analysis/six-month/nbs-labor-20261216.csv"
FINGERPRINT = "7e8a6f4ded5c8b29ebe0ae9bd98ad2d62af391a974c4a23d3cae9d2a7c4558c3"


def dataset():
    data = (Path(__file__).resolve().parents[2] / CSV).read_bytes()
    assert sha256(data).hexdigest() == FINGERPRINT
    rows = list(csv.DictReader(data.decode().splitlines()))
    assert len(rows) == 8 + 3 * 11 + 2
    return rows


@pytest.mark.skipif(
    not os.getenv("CROW_LABOR_CACHE"), reason="requires original reports"
)
def test_raw_sources():
    from lxml import html

    cache = Path(os.environ["CROW_LABOR_CACHE"])
    rows = dataset()
    assert [ix(r["period"]) for r in rows] == [
        m for m in range(ix("2022-05"), ix("2026-04")) if (m - ix("2022-01")) % 12
    ]
    for r in rows:
        p = cache / Path(r["url"]).name
        raw = p.read_bytes()
        meta = json.loads(p.with_suffix(".json").read_bytes())
        assert meta["url"] == r["url"] and meta["taken_at"] == r["retrieved"]
        assert sha256(raw).hexdigest() == r["sha256"] == meta["sha256"]
        assert datetime.fromisoformat(r["retrieved"]).date() >= max(
            date.fromisoformat(r[k]) for k in ("published", "stamped")
        )
        assert str(date.fromisoformat(p.name[1:9])) == r["stamped"]
        dom = html.fromstring(raw.decode("utf8"))
        text = "".join(dom.text_content().split())
        assert r["published"].replace("-", "/") in text
        assert ix(r["period"]) + 1 == ix(r["published"])
        paragraphs = ["".join(e.text_content().split()) for e in dom.xpath("//p")]
        survey = [v for v in paragraphs if "31个大城市城镇调查失业率为" in v]
        assert len(survey) == 2 and survey[0] == survey[1]
        for a, label in zip(
            "NLHM", ("全国城镇", "31个大城市城镇", "本地户籍", "外来户籍"), strict=True
        ):
            piece = survey[0].split(label + "调查失业率为" if a in "NL" else label)[-1]
            if a == "N" and r["period"] == "2022-06":
                piece = piece.split("分别为5.9%、")[1]
            vals = re.findall(r"(\d+)\.(\d)%", piece)
            assert vals and int("".join(vals[0])) == int(r[a])
        for label, k in (
            ("全国城镇调查失业率", "N"),
            ("31个大城市城镇调查失业率", "L"),
        ):
            found = []
            for tr in dom.xpath("//tr"):
                cells = ["".join(e.text_content().split()) for e in tr.xpath("./td")]
                if len(cells) > 1 and label in cells[0]:
                    found.append(cells[1])
            assert found == (
                [f"{int(r[k]) / 10:.1f}"] * 2 if r["period"] >= "2024-02" else []
            )


def timeline(data, g, clock):
    result = {}
    for w in g["windows"]:
        t = w["origin"]
        ready = {ix(r["period"]): r for r in data if r[clock] < w["issued_on"]}
        if not ready:
            continue
        j = max(ready)
        if ix(t) - j not in (1, 2) or j - 12 not in ready:
            continue
        u, v = ready[j - 12], ready[j]
        a, b = [int(v[x]) - int(u[x]) - int(v[y]) + int(u[y]) for x, y in ("LN", "MH")]
        actions = {
            (False, False): "B",
            (True, False): "BC",
            (False, True): "BD",
            (True, True): "PBCD",
        }[a < 0, b < 0]
        result[t] = {
            "period": v["period"],
            "prior": u["period"],
            "large": a,
            "migrant": b,
            "actions": actions,
            "available": max(u[clock], v[clock]),
        }
    return result


def verify_timing(q, events, rows):
    gains = {t: sum(r["net"] for r in rows if r["origin"] == t) for t in events}
    assert (
        gains == q["months"] and sum(max(0, v) for v in gains.values()) == q["oracle"]
    )
    for a in "PBCD":
        selected = [t for t, x in events.items() if a in x["actions"]]
        expected = fsum(
            sum(v for u, v in gains.items() if u[:4] == t[:4])
            / sum(u[:4] == t[:4] for u in events)
            for t in selected
        )
        assert q[a] == {
            "selected": len(selected),
            "used": len({r["origin"] for r in rows if r["origin"] in selected}),
            "net": sum(gains[t] for t in selected),
            "expectation": pytest.approx(expected),
        }


def verify_part(q, events, seq, keys, values, truth, prices, dates, s, issued):
    rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
    expected = set()
    for t, info in events.items():
        m = ix(t) - (2 if s == "initial" else 1)
        assert dates[m] <= issued[t] < dates[m + 1]
        for k in keys:
            history = [prices[i][k] for i in range(m - 5, m + 1)]
            v = values[t, k]
            if (
                v["cap"] >= 0
                or history[5] <= 1000
                or prod(history[3:]) <= prod(history[:3])
            ):
                continue
            expected.add((t, k))
            r = rows[t, k]
            assert (
                r["ticks"] == history
                and ix(r["month"]) == m
                and r["issued"] == issued[t]
            )
            assert v["cap"] == r["cap"] and r["R"] == v["R"] and r["stage"] == s
            assert r["actions"] == info["actions"]
            assert sign(truth[t, k]) == r["net"] and truth[t, k] == pytest.approx(
                r["y"], abs=1e-10
            )
            assert r["adverse"] == sign(
                prod(prices[i][k] * 2 - 1 for i in range(ix(t) + 1, ix(t) + 7))
                - 2000**6
            )
            for a in info["actions"]:
                v[a] = min(-v["cap"], -v["R"] / 2)
                assert v[a] == r["value"]
    assert rows.keys() == expected and len(rows) == len(q["ledger"])
    verify_timing(q["timing"], events, list(rows.values()))
    check_scores(q, seq, keys, values, truth, rows)
    for tag, dateset in (("all", seq), ("recent", seq[-70:]), ("late", seq[-52:])):
        for a in "PBCD":
            losses = [
                abs(-abs(values[t, k][a]) - truth[t, k])
                if (t, k) in rows
                else abs(values[t, k]["cap"] - truth[t, k])
                for t in dateset
                for k in keys
            ]
            assert q[tag]["shrink"][a] == pytest.approx(
                fsum(losses) / len(losses), abs=1e-10
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_labor():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA and doc["sources"][CSV] == FINGERPRINT

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    base, mirror, span = map(read, (BASE, MIRROR, SPAN))
    data = [dict(r, archive=max(r["published"], r["stamped"])) for r in dataset()]
    pairs = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        assert not timeline(data, g, "retrieved")
        for clock in ("archive", "published"):
            events = timeline(data, g, clock)
            assert results[s][clock]["timeline"] == events
            for group in GROUPS:
                keys = g["groups"][group]
                seq = list(issued) if group == "primary" else list(issued)[19:]
                values = cap_values(keys, seq, s, group, fs, mirror, span)
                references(values, base[s][group], {"fold": "D"})
                q = results[s][clock][group]
                verify_part(
                    q, events, seq, keys, values, truth, prices, dates, s, issued
                )
                pairs[clock, group].extend(q["ledger"])
    for (clock, group), rows in pairs.items():
        for z in results.values():
            assert z[clock][group]["paired"] == combine(rows)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
