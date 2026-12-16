import pytest

from scripts.analysis.city_paired_bands import PANEL, decide, flags, forecast

OLD = [[992, 994, 996], [995, 995, 995]]
NEW = [[998, 999, 999], [1003, 1001, 998]]


def test_same_size_not_just_number_of_bands() -> None:
    f = flags(OLD, NEW, [991, 990], [999, 1003])
    assert f["B"] and f["012"] and f["A"] and not f["W"] and not f["M"]
    new = [NEW[0], [998, 1001, 1003]]
    g = flags(OLD, new, [990, 991], [999, 1003])
    assert g["A"] and g["M"] and not g["B"] and g["210"]
    h = flags([OLD[0], [995, 996, 995]], NEW, [990, 991], [999, 1000])
    assert h["W"] and not h["M"]


def test_strict_peer_majority_and_missing_bands_keep_the_denominator() -> None:
    def call(n=-1, others=26, old=OLD, new=NEW):
        return decide(n, [994, 993, 994], others, old, new, [999, 1002])

    assert call()["forecast_pct"]["B"] == 0.5
    for k in (
        call(others=25),
        call(n=1),
        call(new=[None, NEW[1]]),
        call(old=[OLD[0], [995, 995, None]]),
    ):
        assert not k["flip"] and not k["roll"]
        assert k["forecast_pct"]["N"] == k["forecast_pct"]["B"]
    assert not decide(-1, [990, 991, 1001], 51, OLD, NEW, [999, 1002])["eligible"]


def test_forecast_does_not_read_current_update_prices_or_labels() -> None:
    cal = {}
    for i in range(3):
        s = min(i, 1)
        cal[f"2023-0{i + 1}"] = {
            "public": f"2023-0{i + 2}-16",
            "old": dict.fromkeys(PANEL, OLD[s]),
            "new": dict.fromkeys(PANEL, NEW[s]),
            "overall": dict.fromkeys(PANEL, 999 + i * 2),
        }
    cells = {
        k: {"ticks": [990, 993, 994, 1009], "forecast_pct": {"I": -1, "N": 1}}
        for k in PANEL
    }
    w = {
        "origin": "2023-04-12",
        "issued_on": "2023-04-16",
        "label_ready": "2023-11-16",
        "cities": cells,
    }
    before = forecast(w, cal, "initial")
    assert before["北京"]["flip"] and before["北京"]["others"] == 51
    assert not forecast(w, cal, "revision")["北京"]["flip"]
    for c in cells.values():
        c["ticks"][-1] = 990
        c["forecast_pct"]["N"] = -1
    cal["2023-03"]["new"] = {}
    assert forecast(w, cal, "initial") == before
    cal["2023-02"]["public"] = "2023-04-13"
    with pytest.raises(ValueError, match="public day"):
        forecast(w, cal, "initial")
