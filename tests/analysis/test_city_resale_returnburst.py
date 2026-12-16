import pytest

from scripts.analysis.city_resale_returnburst import audit, veto


@pytest.mark.parametrize("side", [1, -1])
def test_exclude_self_and_drop_one_return(side):
    old = {k: (-side, side) for k in range(5)}
    now = {k: (side, side) if k < 2 else old[k] for k in old}
    q = veto(old, now, 0)
    assert q["C"] and q["Y"] and not q["B"]
    now[2] = now[1]
    q = veto(old, now, 0)
    assert q["B"] and not q["R"]
    now[3] = (side, -side)
    q = veto(old, now, 0)
    assert not q["B"] and q["C"]
    old[3] = (-side, -side)
    q = veto(old, now, 0)
    assert q["P"] and not q["B"]
    assert veto(old, now, 3)["H"] and not veto(old, now, 3)["B"]


def test_empty_flip_pool_and_wrong_origin():
    assert not any(veto({0: (1, -1)}, {0: (-1, -1)}, 0).values())
    with pytest.raises(ValueError, match="not a reversal"):
        veto({0: (1, -1)}, {0: (1, -1)}, 0)


def test_two_month_exclusion(monkeypatch):
    from scripts.analysis.city_resale_returnburst import previous

    monkeypatch.setattr(previous, "audit", lambda rows: {"removed": rows})
    rows = {
        "2015-09-12": {"net": 6},
        "2019-12-12": {"net": 10},
        "2019-11-12": {"net": -2},
    }
    assert audit(rows)["excluding_known_net"] == -2
