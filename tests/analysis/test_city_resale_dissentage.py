from scripts.analysis.city_resale_dissentage import advance, by_event, ceiling, choices


def test_left_censor_and_reset():
    assert advance(None, True, "2013-05") is None
    state = advance(None, False, "2013-06")
    assert advance(state, True, "2013-07") == (1, "2013-07")
    assert advance((1, "2013-07"), True, "2013-08") == (2, "2013-07")
    assert advance((2, "2013-07"), False, "2013-09") == state


def test_sides_are_mutually_exclusive_at_quarter_and_half_year():
    assert [choices(a, 1) for a in (3, 4, 6, 7)] == ["PBD", "D", "D", ""]
    assert [choices(a, -1) for a in (3, 4, 6, 7)] == ["", "PC", "PC", "PCD"]


def test_mixed_event_and_date_exclusions():
    r = {"start": "2021-10", "actions": "PBD", "net": 1, "city": "杭州"}
    other = dict(r, city="北京", start="2022-01", actions="PC")
    z = by_event([r, r, other], "P")
    assert z["balance"] == 2 and z["outside"] == 0 and z["counts"]["2021-10"] == 2
    assert by_event([r, r, other], "B")["outside"] == 0
    assert by_event([r, r, other], "C")["outside"] == 0


def test_common_cut_does_not_optimize_each_panel_separately():
    r = {"age": 2, "h": 1, "net": 1, "origin": "2022-01-12"}
    x = dict(r, h=-1)
    assert ceiling([[r], [x]]) == {"cuts": 2, "max_worst": 0}
    assert ceiling([[r], [dict(x, age=3)]])["max_worst"] == 1
    assert ceiling([[r], [dict(x, age=3, origin="2023-02-12")]])["max_worst"] == 0
