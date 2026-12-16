from scripts.analysis.city_resale_fundcheck import flags


def test_missing_or_unconfirmed_fund_not_bearish():
    volume = {"price": True, "down": True}
    assert flags(volume, None) == "D"
    assert flags(volume, {"q": -1, "change": None}) == "BD"
    assert flags(volume, {"q": 0, "change": -1}) == "D"
    assert flags(volume, {"q": -1, "change": 0}) == "BD"
    ratio = {"q": -1, "change": -1}
    assert flags(volume, ratio) == "PBCD"
    assert flags(dict(volume, down=False), ratio) == "C"
    assert flags(dict(volume, price=False), ratio) == ""
    assert flags(None, ratio) == ""
