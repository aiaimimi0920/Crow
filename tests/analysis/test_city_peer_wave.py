import pytest

from scripts.analysis.run_city_peer_wave import decide


def votes(n):
    return {str(i): {"Z": -1 if i < n else 1, "U": 1} for i in range(16)}


def test_quarter_change_against_current_sign_and_volume_veto():
    c = {"forecast_pct": dict.fromkeys("UQTDZ", 2)}

    def signs(old, n, local=0):
        v = decide(c, "outside", votes(n), votes(old), local)
        return [v["forecast_sign"][k] for k in "BMNX"]

    assert signs(4, 8) == [1] * 4
    assert signs(6, 9) == [1, -1, 1, 1]
    assert signs(5, 9) == [-1, -1, -1, 1]
    assert signs(5, 9, 1) == [1] * 4
    c["forecast_pct"]["D"] = -4
    assert signs(5, 9) == [1, 1, -1, 1]


def test_no_backfill_or_self_vote():
    c = {"forecast_pct": dict.fromkeys("UQTDZ", -2)}
    assert decide(c, "0", votes(5), {}, 1)["forecast_sign"]["M"] == -1
    v = decide(c, "5", votes(5), votes(9), 1)
    assert v["opposed"]["Z"] == [7, 10] and v["forecast_sign"]["B"] == -1
    with pytest.raises(ValueError, match="membership"):
        decide(c, "0", votes(5), {"other": {}}, 1)
