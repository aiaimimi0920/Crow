import pytest

from scripts.analysis.city_resale_areaflow import attribution, contrast, latest, select


def test_new_report_is_not_usable_on_its_publication_day():
    data = {
        "2017-03": {"available": "2017-05-02"},
        "2018-03": {"available": "2018-08-06"},
    }
    w = {"origin": "2018-08-12", "issued_on": "2018-08-06"}
    assert latest(data, w)["state"] == "stale"
    assert latest(data, {**w, "issued_on": "2018-08-12"})["state"] == "ok"
    assert (
        latest(data, {**w, "origin": "2018-09-12", "issued_on": "2018-09-12"})["state"]
        == "stale"
    )


def test_reject_missing_and_scope_without_backfill():
    data = {
        m: {"available": m[:4] + "-05-01"}
        for m in ("2021-03", "2022-03", "2023-03", "2025-03")
    }
    for y, tag in [
        (2020, "unavailable"),
        (2022, "ok"),
        (2023, "scope"),
        (2025, "missing_pair"),
    ]:
        w = {"origin": f"{y}-05-12", "issued_on": f"{y}-05-12"}
        assert latest(data, w)["state"] == tag


def test_conservative_rounding_and_offsetting_bills():
    f = {"N": 1, "L": 1, "J": 1}
    zero = [0] * 4
    x = contrast([-1, -1, -1, 0], zero)
    assert select(f, 999, x, False) == "E"
    x = contrast([-2, -2, -1, 2], zero)
    assert select(f, 999, x, False) == "PFABCDEH"
    assert select(f, 999, x, True) == "PABCDEH"
    assert select(f, 1000, x, False) == "D"


def test_opposite_calls_and_protection():
    f = {"N": -1, "L": -1, "J": -1}
    x = contrast([2, 10, -7, 1], [0] * 4)
    assert select(f, 1001, x, False) == "PWFABCDEU"
    for k in f:
        assert not select({**f, k: 1}, 1001, x, False)
    assert not select(f, 1001, None, False)
    with pytest.raises(ValueError):
        contrast([2], [0] * 4)


def sample(sign, truth, flag):
    return {
        "forecast_sign": {"J": sign, "E": -sign, "P": -sign if flag else sign},
        "observed_sign": truth,
    }


def test_group_by_sign_and_delete_both_uses_of_a_table():
    w = {
        "credit": {"month": "2019-06", "prior": "2018-06"},
        "cities": {
            "武汉": sample(1, -1, True),
            "宜昌": sample(1, 1, False),
            "北京": sample(-1, -1, False),
        },
    }
    x = {
        "credit": {"month": "2020-06", "prior": "2019-06"},
        "cities": {"温州": sample(-1, 1, True)},
    }
    h = attribution([w, x], "P")
    assert h["net"] == 2 and h["drop_one_table"] == 0 and h["expected"] == 1
    assert h["by_region"] == {"湖北": 1, "浙江": 1}


def test_reject_out_of_pool_moves():
    c = sample(1, -1, True)
    c["forecast_sign"]["E"] = 1
    with pytest.raises(ValueError):
        attribution([{"cities": {"武汉": c}}], "P")
