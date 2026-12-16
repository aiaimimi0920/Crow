import pytest

from scripts.analysis.city_resale_regionsize import adjust, limit, ratio


@pytest.mark.parametrize("j", [-2.0, 2.0])
def test_size_preserves_both_directions(j):
    assert limit(j, -j) == j / 2
    assert limit(j, j * 2) == 1.5 * j
    assert limit(j, 0.75 * j) == 0.75 * j
    assert limit(0, j) == 0
    assert limit(1.1e-10, -1) == 1.1e-10


def test_no_self_vote():
    peers = {1: {"a": 0.5, "b": 0.5, "c": 1.0, "d": 1.5, "e": 1.5}}
    assert ratio(peers, "a", 1) == 1.25
    assert ratio(peers, "a", -1) == 1
    del peers[1]["b"]
    assert ratio(peers, "a", 1) == 1


def test_share_only_in_scope_and_same_sign():
    def row(j, scored=True):
        return {
            "forecast_pct": {"N": j, "L": j, "J": j, "C": j * 2, "D": -j},
            "forecast_sign": {"J": 1 if j > 0 else -1},
            "scored": scored,
        }

    rows = {k: row(1) for k in "abcdef"}
    rows["g"] = row(-1)
    rows["h"] = row(1, False)
    out = adjust(rows, "abcdegh")
    assert set(out) == set("abcdegh")
    assert out["a"]["forecast_pct"]["D"] == 1.5
    assert out["g"]["forecast_pct"]["D"] == -1
    assert out["g"]["forecast_pct"]["C"] == -0.5
    assert out["h"]["forecast_pct"]["P"] == 1
