from scripts.analysis.city_resale_regimelead import audit, breakdown, flags, shared


def test_before_and_after_adjustments_exclude_target():
    cs = {
        k: {"forecast_sign": {"L": l, "J": j}}
        for k, l, j in zip("abcde", [1, -1, 1, 0, 1], [1, -1, -1, 0, 1], strict=True)
    }
    v = breakdown(cs, set(cs), set("abcd"), set("abc"), "a")
    assert v["matched"] == [2, 3]
    assert v["donors"] == [2, 2]
    assert flags(v, True) == "PA"
    assert flags(v, False) == "A"
    assert flags(breakdown(cs, set(cs), set("abcd"), set("bcd"), "a"), True) == "PAD"


def test_draw_applies_to_all_eligible_not_just_active():
    ballot = {"allowed": True, "matched": [1, 3], "full": [2, 4]}
    c = {"ballot": ballot, "flags": "", "observed_sign": -1}
    seq = [{"origin": "2024-01-12", "cities": {"a": c}}]
    info = audit(seq, ["a"])
    assert not info["ledger"]
    assert info["expected_n"] == info["expected_net"] == 0.5
    assert info["actual_minus_expected"] == -0.5


def test_shared_month_not_shared_origin():
    def one(t):
        return {
            "windows": [{"origin": t, "reference_month": "2020-03"}],
            "audit": {"primary": {"ledger": {t: {"k": 1}}}},
        }

    results = {"initial": one("2020-05-12"), "revision": one("2020-04-12")}
    assert shared(results, "primary") == 1
