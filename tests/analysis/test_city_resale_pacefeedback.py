"""Check calendar windows without using the feedback estimator."""

from collections import defaultdict
from math import fsum
from statistics import median

import pytest

from scripts.analysis.city_resale_pacefeedback import revise
from tests.analysis import test_city_resale_askwindow as audit
from tests.analysis import test_city_resale_reboundpace as prior
from tests.analysis.test_city_resale_askcredit_replay import ix, sign


def test_window_inclusive_and_missing_months():
    data = defaultdict(list)
    row = {
        "origin": "2024-12-12",
        "city": "北京",
        "speed": "slower",
        "values": {"joint": -2},
        "target": 3,
        "delta": 2,
    }
    for mode in (None, "slower"):
        data[-1, mode] = [
            ("2024-11-15", m + "-12", k, -3 if mode else 4)
            for k, m in enumerate(
                [
                    "2022-05",
                    "2023-02",
                    "2023-03",
                    "2023-04",
                    "2024-01",
                    "2024-04",
                    "2024-05",
                ]
            )
        ]
    result = revise(row, data, "2024-12-12")
    assert result["delta"] == {"R": -3, "L": None, "Y": -3, "M": 4, "T": 2, "G": None}
    assert result["gain"]["R"] == -1
    assert result["gain"]["T"] == 1
    assert not any(revise(row, data, "2024-11-15")["delta"].values())
    assert revise({**row, "city": 0}, data, "2024-12-12")["delta"]["R"] is None


LAST = "city-resale-pacefeedback-20261217-v1.json"
SHA = "776ca80942fbd0d72bf8fd882d51ad1ab05673ec3e7c4f3de17d84d7bdfff19b"


def feedback(rows, prices, dates, issued):
    monthly = defaultdict(dict)
    for r in rows:
        t = ix(r["origin"])
        k = r["city"]
        x = r["values"]["joint"]
        y = 1
        for i in range(t + 1, t + 7):
            y *= prices[i][k]
        residual = (y - 10**18) / 10**16 - x
        for mode in (None, r["speed"]):
            monthly[t, sign(x), mode][k] = residual

    def predict(r):
        t, k = ix(r["origin"]), r["city"]

        def center(width, mode):
            groups = {}
            cities = set()
            for u in range(t - 8, t - 8 - width, -1):
                group = monthly[u, sign(r["values"]["joint"]), mode]
                if not group or any(
                    dates[i] >= issued[r["origin"]] for i in range(u + 1, u + 7)
                ):
                    continue
                peers = group.keys() - {k}
                if peers:
                    groups[u] = median(group[j] for j in peers)
                    cities.update(peers)
            if len(groups) >= 6 and len(cities) >= 6:
                return median(groups.values())
            return None

        a = center(24, r["speed"])
        b = center(24, None)
        agree = a is not None and b is not None and sign(a) == sign(b) != 0
        return {
            "R": a,
            "M": b,
            "L": center(12, r["speed"]),
            "Y": center(36, r["speed"]),
            "G": median([0, a, b]) if agree else None,
            "T": r["delta"] if a is not None else None,
        }

    return predict


def verify(q, base, predict):
    rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
    assert len(rows) == len(q["ledger"]) == len(base["ledger"])
    for r in base["ledger"]:
        result = rows[r["origin"], r["city"]]
        x, y = r["values"]["joint"], r["target"]
        assert result["opposite"] == (sign(x) * sign(y) < 0)
        for arm, d in predict(r).items():
            if d is None:
                assert result["delta"][arm] is None
            else:
                assert d == pytest.approx(result["delta"][arm], abs=1e-10)
            v = median([x * 1.5, x / 2, x + (d or 0)])
            assert sign(x) == sign(v)
            assert result["gain"][arm] == pytest.approx(
                abs(y - x) - abs(y - v), abs=1e-10
            )
    for tag in ("all", "early", "shock", "down", "end", "opposite", "recent"):
        z = q[tag]
        selected = [
            r
            for (t, _), r in rows.items()
            if {
                "all": True,
                "early": ix(t) < ix("2020-01"),
                "shock": ix("2020-01") <= ix(t) < ix("2022-01"),
                "down": ix("2022-01") <= ix(t) < ix("2026-01"),
                "end": ix(t) >= ix("2026-01"),
                "opposite": r["opposite"],
                "recent": ix(t) >= ix("2020-07"),
            }[tag]
        ]
        if tag in ("down", "end"):
            assert z["n"] == base["late"]["n"] * (12 if tag == "down" else 1) // 13
        else:
            assert z["n"] == base[tag]["n"]
        for arm in "RMGLYT":
            gain = fsum(r["gain"][arm] for r in selected) / z["n"]
            assert z[arm]["gain"] == pytest.approx(gain, abs=1e-10)
            if tag in base:
                assert z[arm]["mae"] == pytest.approx(
                    base[tag]["joint"]["mae"] - gain, abs=1e-10
                )


@pytest.mark.skipif(
    not (audit.OUTPUT / LAST).exists(), reason="requires sealed receipt"
)
def test_calendar_replay():
    doc = audit.load(LAST, SHA)
    assert doc["inputs"][prior.LAST] == prior.SHA
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    parent = audit.load(prior.LAST, prior.SHA)["publication_proxy"]
    panel, dates, prices = audit.context(doc)
    for s, g in panel.items():
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        predict = feedback(parent[s]["other48"]["ledger"], prices, dates, issued)
        for name in audit.GROUPS:
            verify(doc["publication_proxy"][s][name], parent[s][name], predict)
