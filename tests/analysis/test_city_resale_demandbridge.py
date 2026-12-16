from datetime import date

import pytest

from scripts.analysis.city_resale_demandbridge import decide, support


def signal(m, x=1, a="V", rare=True):
    return {"month": date(2026, m, 1), "sign": x, "mark": a, "rare": rare}


def test_stop_as_soon_as_first_target_visible_no_recursive_extension():
    rows = [signal(1), signal(2), signal(3, -1, "")]
    assert decide(rows, date(2026, 2, 1)) == ("PABD", ["2026-02", "V", "V"])
    assert decide(rows, date(2026, 3, 1)) == ("", None)
    assert decide(rows + [signal(4, -1, "")], date(2026, 3, 1)) == ("", None)


def test_zero_break_and_new_price_only_positive_supersede_old_alert():
    rows = [signal(1), signal(2)]
    assert decide(rows + [signal(3, 0, "")], date(2026, 2, 1)) == ("", None)
    assert decide(rows + [signal(3, 1, "")], date(2026, 2, 1))[0] == "D"


def test_consecutive_direct_support_can_switch_channels_without_faking_same_source():
    m = date(2026, 2, 1)
    assert decide([signal(1), signal(2, 1, "C")], m)[0] == "PAD"
    assert decide([signal(1, 1, "C"), signal(2, 1, "VC", False)], m)[0] == "PAC"
    assert decide([signal(2)], m)[0] == "A"


def test_support_requires_local_action_and_exact_positive_original():
    w = [{"origin": "t", "cities": {"北京": {"forecast_pct": {"J": 1}}}}]
    r = ["t", "北京", -2, 1, -1, {"joint": {"北京": "V"}}]
    assert support([r], w) == {("t", "北京"): "V"}
    for rows in ([r, r], [r[:-1] + [{}]], [r[:3] + [2] + r[4:]]):
        with pytest.raises(ValueError, match="unmatched"):
            support(rows, w)
