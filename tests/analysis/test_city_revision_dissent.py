import pytest

from scripts.analysis.run_city_revision_dissent import predict


def test_two_majorities_and_local_nonconfirmation() -> None:
    peers = [[999, 1000, 999]] * 7 + [[1000] * 3] * 6
    v = predict(-2, 1, 1001, peers)
    assert v["votes"] == [7, 7]
    assert v["forecast_pct"] == {
        "I": -2,
        "N": 1,
        "B": -2,
        "M": -2,
        "A": -2,
        "W": 1,
        "H": 0.5,
    }
    assert predict(-2, 1, 1000, peers)["forecast_pct"]["W"] == -2
    assert predict(-2, -1, 999, peers)["forecast_pct"]["B"] == -1
    assert predict(-2, 0, 999, peers)["forecast_pct"]["B"] == 0
    peers[0] = [1002, 1002, 999]
    v = predict(-2, 1, 999, peers)
    assert (
        v["votes"] == [7, 6]
        and v["forecast_pct"]["B"] == 1
        and v["forecast_pct"]["M"] == -2
    )
    with pytest.raises(ValueError, match="incomplete"):
        predict(1, -2, 1000, peers[:12])
