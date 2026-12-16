"""Reconstruct dated disclosure pairs, power and all-arm scores without the model."""

import csv
import os
from collections import Counter, defaultdict
from datetime import date, datetime
from hashlib import sha256
from itertools import product
from math import fsum, prod
from pathlib import Path

import pytest

from tests.analysis.test_city_resale_labor_replay import (
    BASE,
    GROUPS,
    LAYER,
    MIRROR,
    ROOT,
    SPAN,
    cap_values,
    check_scores,
    combine,
    context,
    ix,
    load,
    outcomes,
    plans,
    references,
    sign,
    verify_timing,
)

LAST = "city-resale-sectorwatch-20261216-v1.json"
SHA = "8c226c74dda3fa358c9907cb3bb097e9019b658497dea27e16cc94f0a1ca88d0"
CSV = "docs/analysis/six-month/nbs-sector-20261216.csv"
SOURCE = "docs/analysis/six-month/CITY_PMI_SOURCES_20261213.csv"
COPY = SOURCE.replace("PMI_", "PMI_DATED_")
HOME = Path(__file__).resolve().parents[2]


def table(name):
    return list(csv.DictReader((HOME / name).read_text(encoding="utf8").splitlines()))


@pytest.mark.skipif(
    not os.getenv("CROW_SECTOR_CACHE"), reason="requires 160 original releases"
)
def test_original_sector_text():
    import json

    from lxml import html

    cache = Path(os.environ["CROW_SECTOR_CACHE"])
    index = {(r["period"], r["edition"]): r for r in table(CSV)}
    assert len(index) == len(table(CSV)) == 160
    for edition, source in (("original", SOURCE), ("copy", COPY)):
        for ref in table(source):
            m = ref["observation_month"]
            r = index.pop((m, edition))
            name = Path(ref["source_url"]).name
            if edition == "copy":
                name = f"copy-{m}.html"
            elif "ln.gov.cn" in ref["source_url"]:
                name = f"{m}.html"
            p = cache / name
            raw = p.read_bytes()
            meta = json.loads(p.with_suffix(".json").read_bytes())
            assert (
                meta["taken_at"] == r["retrieved"] and ref["source_url"] == meta["url"]
            )
            assert r["sha256"] == meta["sha256"] == sha256(raw).hexdigest()
            doc = html.fromstring(raw.decode("utf-8-sig"))
            text = "".join(doc.text_content().lower().split())
            day = ref.get("public_by_day", ref.get("report_day"))
            assert (
                day in text
                or day.replace("-", "/") in text
                or date.fromisoformat(day).strftime("%Y年%m月%d日") in text
            )
            key = "realestate" if "/english/" in ref["source_url"] else "房地产"
            assert (key in text) == (r["status"] == "below")
            for part in text.split(key)[1:]:
                if key == "房地产":
                    clause = part.split("。")[0].split("，")[0]
                    assert any(
                        x in clause for x in ("低于临界点", "临界点以下", "收缩区间")
                    )
                else:
                    sentence = part.split(".")[0]
                    assert any(
                        x in sentence
                        for x in (
                            "belowthethreshold",
                            "lowerthanthethreshold",
                            "inthecontraction",
                        )
                    )
    assert not index


def calendar():
    states = {(r["period"], r["edition"]): r for r in table(CSV)}
    rows = {}
    alt = {r["observation_month"]: r for r in table(COPY)}
    for i, r in enumerate(table(SOURCE)):
        m = r["observation_month"]
        assert ix(m) == ix("2018-01") + i
        a = states[m, "original"]
        day = r["public_by_day"]
        stamp = (
            day
            if "ln.gov.cn" in r["source_url"]
            else str(date.fromisoformat(Path(r["source_url"]).stem[1:9]))
        )
        public = day if stamp == "2023-02-03" else max(day, stamp)
        paired = public
        acquired = datetime.fromisoformat(a["retrieved"]).date()
        if m in alt:
            b = states[m, "copy"]
            assert b["status"] == a["status"]
            paired = max(public, alt[m]["report_day"], alt[m]["url_day"])
            acquired = max(acquired, datetime.fromisoformat(b["retrieved"]).date())
        rows[ix(m)] = (
            m,
            a["status"] == "below",
            int(r["services_orders"].replace(".", "")),
            {
                "paired": paired,
                "published": public,
                "strict": max(stamp, day),
                "retrieved": str(acquired),
            },
        )
    return rows


def timeline(data, issued, clock):
    result = {}
    for t, day in issued.items():
        u, v = ix(t) - 2, ix(t) - 1
        if u not in data or v not in data:
            continue
        m, weak, o, dates = data[v]
        prior = data[u][1]
        d = max(dates[clock], data[u][3][clock])
        if d >= day:
            continue
        active = {"C": weak, "D": o > 500, "B": weak and not prior}
        active["P"] = active["B"] and active["D"]
        result[t] = {
            "month": m,
            "previous": prior,
            "below": weak,
            "available": d,
            "orders": o,
            "actions": "".join(a for a in "PBCD" if active[a]),
        }
    return result


def verify_shifts(q, times):
    monthly = q["timing"]["months"]
    by_year = defaultdict(list)
    alerts = {}
    for t in times:
        by_year[t[:4]].append(t)
        if "P" in times[t]["actions"]:
            alerts[t] = [sum(r["origin"] == t for r in q["ledger"]), monthly[t]]
    assert q["alerts"] == alerts
    assert q["unknown_net"] == sum(
        v for t, (_, v) in alerts.items() if t not in {"2020-08-12", "2021-06-12"}
    )
    offsets = []
    for group in by_year.values():
        if not set(group).intersection(alerts):
            continue
        offsets.append(
            [
                sum(
                    monthly[t]
                    for t, u in zip(group, group[i:] + group[:i], strict=True)
                    if u in alerts
                )
                for i in range(len(group))
            ]
        )
    expected = Counter(map(sum, product(*offsets)))
    net = sum(v for n, v in alerts.values())
    assert q["rotations"] == {
        "net": net,
        "total": expected.total(),
        "ge": sum(n for v, n in expected.items() if v >= net),
        "distribution": {str(k): n for k, n in expected.items()},
    }


def compare(q, times, keys, seq, values, s, issued, truth, prices):
    rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
    assert len(rows) == len(q["ledger"])
    assert rows.keys() == {
        j for j, v in values.items() if j[0] in times and v["cap"] > 0
    }
    for (t, k), r in rows.items():
        v = values[t, k]
        assert r["cap"] == v["cap"] and r["R"] == v["R"] and r["h"] == 1
        assert (
            r["stage"] == s
            and r["issued"] == issued[t]
            and ix(r["month"]) == ix(t) - (2 if s == "initial" else 1)
        )
        assert r["net"] == -sign(truth[t, k]) and r["y"] == pytest.approx(
            truth[t, k], abs=1e-10
        )
        assert r["adverse"] == sign(
            2000**6 - prod(2 * prices[i][k] + 1 for i in range(ix(t) + 1, ix(t) + 7))
        )
        assert r["actions"] == times[t]["actions"] and r["value"] == -v["cap"] / 2
        for a in r["actions"]:
            v[a] = -v["cap"] / 2
    check_scores(q, seq, keys, values, truth, rows)
    verify_timing(q["timing"], times, list(rows.values()))
    verify_shifts(q, times)
    for tag, ts in (("all", seq), ("recent", seq[-70:]), ("late", seq[-52:])):
        for a in "PBCD":
            mae = fsum(
                abs((v["cap"] / 2 if v[a] != v["cap"] else v["cap"]) - truth[j])
                for j, v in values.items()
                if j[0] >= ts[0]
            ) / (len(ts) * len(keys))
            assert q[tag]["shrink"][a] == pytest.approx(mae, abs=1e-10)


def independent(doc, make_timeline, audit=None):
    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    base, mirror, span = map(read, (BASE, MIRROR, SPAN))
    data = calendar()
    results = doc["publication_proxy"]
    pairs = defaultdict(list)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        assert not timeline(data, issued, "retrieved")
        for clock in ("paired", "published", "strict"):
            times = make_timeline(data, issued, clock)
            assert results[s][clock]["timeline"] == times
            for group in GROUPS:
                keys = g["groups"][group]
                seq = list(issued) if group == "primary" else list(issued)[19:]
                values = cap_values(keys, seq, s, group, fs, mirror, span)
                references(values, base[s][group], {"fold": "D"})
                q = results[s][clock][group]
                compare(q, times, keys, seq, values, s, issued, truth, prices)
                if audit:
                    audit(results[s], group, clock, seq, issued, keys, values, truth)
                pairs[clock, group].extend(q["ledger"])
    for (clock, group), rows in pairs.items():
        for z in results.values():
            assert z[clock][group]["paired"] == combine(rows)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_sectorwatch():
    doc = load(LAST, SHA)
    for name in (CSV, SOURCE, COPY):
        assert doc["sources"][name] == sha256((HOME / name).read_bytes()).hexdigest()
    assert (
        doc["inputs"]["city-resale-demandnet-20261216-v1.json"]
        == "f665d46cc6f625c91f2aab5e3b192411b07bcc2a3830605dc258592f256ec794"
    )
    independent(doc, timeline)
