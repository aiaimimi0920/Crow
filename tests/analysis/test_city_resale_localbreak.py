from datetime import date

from scripts.analysis.city_registered_volume import Record
from scripts.analysis.city_resale_localbreak import action, audit
from scripts.analysis.city_resale_signedrelease import view


def vote(steady=True, status="ok"):
    return {"weak": True, "steady": steady, "robust": False, "status": status}


def test_peer_partition_and_no_imputation():
    a = action(-2, True, vote(), vote())
    assert a["S"] == a["C"] == a["P"] == 1
    assert a["R"] == a["M"] == a["I"] == -2
    b = action(-2, True, vote(), vote(False, "gap"))
    assert b["M"] == b["S"] == 1 and b["P"] == b["I"] == -2
    c = action(-2, True, vote(), vote(False))
    assert c["I"] == c["S"] == 1 and c["M"] == c["P"] == -2
    assert action(-2, True, vote(False), vote())["P"] == 1


def test_bearish_and_down_required():
    a = action(-2, False, vote(), vote())
    assert a["S"] == -2 and a["B"] == 1
    assert set(action(-2, True, {**vote(), "weak": False}, vote()).values()) == {-2}
    assert set(action(2, True, vote(), vote()).values()) == {2}


def test_signed_current_month_same_day_rejected():
    m = date(2025, 12, 1)
    r = Record(m, date(2025, 12, 31), date(2026, 1, 12), 12000)
    assert view({m: [r]}, "2026-01-12", "2026-01-12", 1)["status"] == "missing_current"


def test_spaced_counts_city_specific_first_event():
    rows = []
    for i in range(7):
        cs = {}
        for k in ("北京", "深圳"):
            active = i in (0, 1, 6) if k == "北京" else i == 1
            cs[k] = {
                "forecast_sign": dict.fromkeys("SBCIMRP", 1 if active else -1)
                | {"J": -1},
                "forecast_pct": {"J": -2},
                "observed_sign": 1,
                "observed_pct": 1,
                "signing": {**vote(), "market_down": True, "bearish": True},
            }
        rows.append({"origin": f"2025-{i + 1:02}-12", "cities": cs})
    z = audit(rows)
    assert z["spaced"] == 3 and z["drop6"] == 1 and z["before_last_five"] == 4
