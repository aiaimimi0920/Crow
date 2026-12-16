from scripts.analysis.city_resale_midshort import action, audit, ceiling, net, warnings


def test_progress_is_signed_relative_to_original_direction():
    for h in (1, -1):
        assert warnings(h * 2, h, [1000] * 3) == (h, True, False, True)
        assert warnings(h, h, [1000] * 3) == (h, False, False, True)
        assert warnings(h, -h, [1000] * 3) is None
        assert warnings(h, 0, [1000] * 3) is None
        assert warnings(0, h, [1000] * 3) is None
        assert warnings(h, h, [1000, 1000, 1000 - 6 * h]) == (h, True, True, True)


def test_decimal_equality_is_not_an_alert():
    assert warnings(0.3, 0.1, [1000, 1001, 1000]) == (1, False, False, True)
    assert warnings(-0.2, -0.1, [1000, 999, 1000]) == (-1, False, False, False)


def test_exclude_self_other_direction_and_require_three_strict_majority():
    pools = [set("abcd"), set("efgh")]
    signals = {k: (1, True, False, True) for k in "abcdefgh"}
    assert action("a", signals, pools)[0] == "PACD"
    signals["a"] = (1, False, False, True)
    assert action("a", signals, pools)[0] == "CD"
    signals["c"] = (-1, True, True, True)
    assert action("a", signals, pools) == ("", [[2, 2, 0, 2], [4, 4, 0, 4]])
    signals["c"] = signals["b"]
    signals["e"] = signals["f"] = signals["a"]
    assert action("a", signals, pools)[0] == "C"
    assert action("i", signals, pools) == ("", None)


def test_tied_weakest_pool_cannot_be_split_for_ceiling():
    def row(x, n, gain):
        return "2022", {"peers": [[3, 3], [n, x]], "flags": "A"}, gain

    rows = [row(3, 4, -1), row(2, 3, 1), row(4, 6, -1), row(2, 2, 1)]
    assert ceiling(rows) == 0
    assert ceiling(rows + [row(3, 3, 1)]) == 1
    assert ceiling([]) == 0


def test_downward_call_with_positive_truth_is_saved():
    c = {
        "peers": [[3, 3], [4, 4]],
        "flags": "PA",
        "forecast_sign": {"J": -1},
        "observed_sign": 1,
    }
    a = audit([{"origin": "2021-08", "cities": {"a": c}}], ["a"])
    assert net(a, "all") == 1
    assert net(a, "rest") == 0
    assert a["down"]["all"]["P-B"]["saved"] == 1
