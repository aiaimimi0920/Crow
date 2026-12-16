from scripts.analysis import city_resale_fundstep as model


def test_both_intervals_cover_exact_ratio_and_touch_is_not_strict():
    raw, implied = model.interval((120, 60, 100, 50), (200, 200))
    for lo, hi in (raw, implied):
        assert lo < 1.2 < hi
    assert model.compare((2, 3), (1, 2)) == 0
    assert model.interval((120, 60, 100, 99), (200, 200)) is None


def test_acceleration_can_be_negative_while_both_levels_grow():
    info = {"reference_month": "2021-05", "issued_on": "2021-07-12"}
    data = {}
    for year, values, rates in [
        (2021, [400, 900, 1200], [1000, 1250, 1000]),
        (2020, [200, 400, 600], [0, 0, 0]),
    ]:
        for j, (x, y) in enumerate(zip(values, rates, strict=True), 3):
            data[f"{year}-0{j}"] = ("2021-06-15", (x, x), (y, y))
    assert model.signal(data, info) == (-1, -1, -1, 1)
    assert model.signal(data, dict(info, issued_on="2021-06-15")) is None
    for year in (2023, 2024):
        shifted = {str(int(k[:4]) + year - 2021) + k[4:]: v for k, v in data.items()}
        assert model.signal(shifted, dict(info, reference_month=f"{year}-05")) is None


def test_price_confirmation_only_for_the_local_arms():
    f = {"A": 1, "N": 2, "D": 1}
    q, tag = model.decide(f, -2, (-1, -1, 1, 1), (1001, 1000))
    assert tag == "pace" and q["C"] == -1 and q["B"] == 1
    r, tag = model.decide(f, -2, (-1, -1, 1, -1), (999, 1001))
    assert tag == "both" and r["B"] == r["R"] == -1
