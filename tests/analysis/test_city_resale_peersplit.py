from scripts.analysis.run_city_resale_peersplit import decide, origin


def test_identify_which_party_left_the_consensus():
    assert origin(1, -1, 1, 1) == "peer"
    assert origin(1, -1, -1, -1) == "local"
    assert origin(1, -1, 1, -1) == "lasting"
    assert origin(1, -1, -1, 1) == "ambiguous"
    assert origin(1, -1, 0, 0) == "ambiguous"
    assert origin(0, -1, 1, 1) is None
    assert origin(1, 1, -1, -1) is None


def test_delayed_action_is_at_second_date_only():
    first = decide(-2, True, "peer", None)
    assert first["B"] == 1 and first["P"] == -2
    later = decide(-3, True, "lasting", "peer")
    assert later["P"] == 1.5 and later["B"] == -3
    assert decide(-3, True, "lasting", "lasting")["P"] == -3
    assert decide(-3, True, "ambiguous", "peer")["P"] == -3
    assert decide(-3, False, "lasting", "peer")["P"] == -3
    assert decide(-3, False, "peer", None)["H"] == 1.5
