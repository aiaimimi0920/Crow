from scripts.analysis.run_city_review_rotation import deltas, rotate


def test_preserve_capacity_and_refill_by_original_rank():
    lists = [list("ABCDEFG")] * 3
    a, repeats = rotate(lists, 5)
    assert a == [list("ABCDE"), list("FGABC"), list("ABCDE")]
    assert repeats == 8
    b, count = rotate(lists, 1)
    assert b[-1] == list("DEABC") and count == 8
    assert rotate(lists, 0) == ([list("ABCDE")] * 3, 10)


def test_cooldown_expires_after_five_origins():
    v = list("ABCDE")
    assert rotate([v, [], [], [], [], [], v], 5) == ([v, [], [], [], [], [], v], 0)
    assert rotate([v, [], [], [], [], v], 5)[1] == 5


def test_credit_once_at_event_start_even_if_found_late():
    g = [("北京", [0, 3]), ("武汉", [1]), ("宜昌", [2, 3])]
    a = [[], ["武汉"], [], ["北京", "宜昌"]]
    b = [["北京"], [], [], ["北京"]]
    assert deltas(g, a, b).tolist() == [[0, -1], [1, 1], [1, 0], [0, 0]]
