import pytest

from scripts.analysis.city_local_deposits import beijing, xiamen


def test_beijing_only_current_month() -> None:
    rows: list[list] = [[""]] * 4 + [
        [k, 40, n, ""]
        for k, n in zip(
            (
                "各项存款",
                "（一）境内存款",
                "1.住户存款",
                "（1）活期存款",
                "（2）定期及其他存款",
            ),
            (90, 85, 70.005, 20.005, 50),
            strict=True,
        )
    ]
    assert beijing(rows, "2025-02") == (7001, 2001)
    rows[-1][-1] = 30
    with pytest.raises(ValueError, match="future"):
        beijing(rows, "2025-02")


def test_old_balance_not_annual_change() -> None:
    rows: list[list] = [[""]] * 3 + [
        ["各项存款合计"],
        ["（一）境内存款"],
        ["1.住户存款", 55, -2],
        ["（1）活期存款", 21, -1],
        ["（2）定期及其他存款", 34, -1],
    ]
    assert beijing(rows, "2019-08") == (5500, 2100)
    rows[-1][1] = 35
    with pytest.raises(ValueError, match="unreconciled"):
        beijing(rows, "2019-08")


def test_xiamen_rmb_only() -> None:
    rows: list[list] = [[""]] * 3 + [
        ["一、各项存款"],
        ["㈠境内存款"],
        ["⒈住户存款", 110, 90, 3],
        ["⒉非金融企业存款"],
    ]
    assert xiamen(rows) == 9000
    rows[-2][0] = "⒉非金融企业存款"
    with pytest.raises(ValueError, match="block"):
        xiamen(rows)
