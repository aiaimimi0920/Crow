"""Check original cutoffs and recompute scores without ledger deltas."""

import json
import os
from hashlib import sha256
from math import fsum
from pathlib import Path

import pytest

from scripts.analysis.city_resale_askwindow import agrees, confirm, register
from scripts.analysis.run_city_resale_askwindow import ROOT, SOURCE, SOURCE_SHA
from tests.analysis.test_city_resale_askcredit_replay import (
    BASE,
    GROUPS,
    JOINT,
    LAYER,
    MIRROR,
    SPAN,
    calendar,
    cap_values,
    context,
    load,
    outcomes,
    plans,
    references,
    sign,
    verify_ledger,
)
from tests.analysis.test_city_resale_askcredit_replay import (
    LAST as PARENT,
)
from tests.analysis.test_city_resale_askcredit_replay import ROOT as OUTPUT
from tests.analysis.test_city_resale_askcredit_replay import (
    SHA as PARENT_SHA,
)

RAW = (ROOT / SOURCE).read_bytes()
MAY = {"origin": "2019-05-12", "ids": ["8816792"], "city": "北京"}


def articles():
    assert sha256(RAW).hexdigest() == SOURCE_SHA
    return register(RAW, "2026-04-30")


def test_original_precision_and_ambiguous_base():
    assert agrees(10793, 12854, "16.03")
    assert not agrees(107935, 12854, "16")
    assert agrees(14440, 16051, "10")
    assert not agrees(14440, 16051, "10.00")
    assert not agrees(179, 200, "10")
    assert not agrees(181, 200, "10")
    rows = articles()
    conflict = confirm(rows, {**MAY, "origin": "2013-11-12"})
    assert conflict["current"] == [10793, 107935]
    assert conflict["actions"] == "A"
    assert conflict["consistent"] == ["5467571"]
    assert confirm(rows, {**MAY, "origin": "2019-04-12"})["actions"] == ""
    other = next(r for r in rows if r["id"] == "8802781")
    assert not confirm([*rows, {**other, "units": 16050}], MAY)["actions"]


def test_cutoff_metric_and_different_article():
    rows = articles()
    assert set(confirm(rows, MAY)["actions"]) == set("SAC")
    assert not confirm(rows, MAY, 2)["actions"]
    assert not confirm(rows, {**MAY, "city": "武汉"})["actions"]
    assert not confirm(rows, {**MAY, "ids": ["8832697"]})["actions"]
    pair = next(r for r in rows if r["id"] == "8832697")
    assert "W" in confirm([{**pair, "metric": "网签"}], MAY)["actions"]
    assert not confirm([{**pair, "published": MAY["origin"]}], MAY)["actions"]


@pytest.mark.parametrize(
    "old,new",
    [
        (",14440,", ",1444,"),
        (",14440,", ", ,"),
        (",10,,4月份", ",11,,4月份"),
        ("+08:00", "+00:00"),
        (",签约,", ",网签,"),
        ("2019-04,签约", "2019-05,签约"),
        ("https://", "http://"),
        (",截至29日，非整月,", ",,"),
    ],
)
def test_invalid_source(old, new):
    assert old in RAW.decode()
    with pytest.raises(ValueError):
        register(RAW.replace(old.encode(), new.encode(), 1), "2026-04-30")


@pytest.mark.skipif(
    not os.getenv("CROW_ASK_WINDOW"), reason="needs raw article snapshots"
)
def test_originals():
    from lxml import html

    archive = Path(os.environ["CROW_ASK_WINDOW"])
    seen = set()
    rows = articles()
    for r in rows:
        filename = r["id"] + ".shtml"
        f = archive / "secure" / filename
        if not f.exists():
            f = archive / filename
        meta = json.loads(f.with_suffix(".meta").read_bytes())
        assert meta == {k: r[k] for k in ("url", "taken_at", "sha256")}
        raw = f.read_bytes()
        assert sha256(raw).hexdigest() == r["sha256"]
        enc = "utf8" if b"utf-8" in raw[:1000].lower() else "gb18030"
        doc = html.fromstring(raw.decode(enc, errors="replace"))
        (body,) = doc.xpath("//*[@class='left_zw']")
        assert r["anchor"] in "".join(body.text_content().split())
        day = r["published"].replace("-", "年", 1).replace("-", "月") + "日"
        assert day in "".join(doc.text_content().split())
        seen.add(r["id"])
    assert (len(rows), len(seen), sum(bool(r["exclude"]) for r in rows)) == (19, 17, 12)


LAST = "city-resale-askwindow-20261217-v1.json"
SHA = "44a981c687f9c47f7927d82e8291058dbfae58c45c11643e8841553cd900cb7a"


def verify_scores(q, seq, values, truth):
    # Hand-classified from the dated full-month pairs, not the program's ledger.
    october = ("2013-11-12", "北京")
    march = ("2019-04-12", "北京")
    april = ("2019-05-12", "北京")
    masks = {
        "P": {october, march, april},
        "S": {april},
        "A": {october, april},
        "C": {april},
        "W": set(),
    }
    for tag, ts in (("all", seq), ("recent", seq[-70:])):
        base = {j: v["joint"] for j, v in values.items() if j[0] >= ts[0]}
        assert q[tag]["n"] == len(base)
        for k, accepted in masks.items():
            result = q[tag]["arms"][k]
            signals = base.keys() & accepted
            edits = {j for j in signals if sign(base[j]) > 0}
            preds = {j: -v / 2 if j in edits else v for j, v in base.items()}
            assert (result["signals"], result["moves"]) == (len(signals), len(edits))
            assert result["coverage"] == sum(sign(x) != 0 for x in preds.values())
            assert result["hits"] == sum(
                sign(x) == sign(truth[j]) for j, x in preds.items()
            )
            mae = fsum(abs(x - truth[j]) for j, x in preds.items()) / len(preds)
            assert result["mae"] == pytest.approx(mae, abs=1e-10)
            if k != "P":
                assert result["delayed_net"] == 0
                assert (
                    result["drop_report"] == result["drop_six"] == int(len(edits) == 2)
                )


@pytest.mark.skipif(not (OUTPUT / LAST).exists(), reason="requires sealed receipt")
def test_full_panel():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not doc["historical_vintage_verified"]
    assert doc["holiday"]["office_days"] == [19, 15]
    assert doc["holiday"]["implied_prior"] == [10911, 10912]
    assert doc["holiday"]["change_per_office_day_pct"] == pytest.approx(
        [(8355 / 15 / (n / 19) - 1) * 100 for n in (10911, 10912)]
    )

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    base, mirror, span, prior = map(read, (BASE, MIRROR, SPAN, JOINT))
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        for group in GROUPS:
            keys = g["groups"][group]
            seq = list(issued) if group == "primary" else list(issued)[19:]
            values = cap_values(keys, seq, s, group, fs, mirror, span)
            references(values, base[s][group], {"fold": "D"})
            verify_ledger(prior[s][group], seq, keys, issued, values, truth, calendar())
            verify_scores(doc["publication_proxy"][s][group], seq, values, truth)
