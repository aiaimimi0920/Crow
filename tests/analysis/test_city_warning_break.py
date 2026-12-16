import pytest

from scripts.analysis.run_city_warning_break import select


@pytest.mark.parametrize("side", [-1, 1])
def test_local_break_is_symmetric(side: int) -> None:
    info = {"side": side, "both": True, "isolated": True, "minority": True}

    def check(a: int, b: int, c: int) -> dict:
        return select(info, [1000 - side * x for x in (a, b, c)])

    q = check(4, 0, -1)
    assert not q["both"] and not q["quarter"] and q["two"]
    t = check(-5, 1, 1)
    assert not t["both"] and t["quarter"] and not t["two"]
    assert check(0, 0, 0)["both"]
    assert not select(info, [])["both"]


def test_never_extend_parent_scope() -> None:
    alert = {"side": 1, "both": False, "isolated": True, "minority": False}
    v = select(alert, [1003, 1004, 1005])
    assert v["local"] and v["only_echo"]
    assert not any(v[k] for k in ("only_majority", "quarter", "two", "both"))
