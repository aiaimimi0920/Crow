from fractions import Fraction

from scripts.analysis.city_resale_volanchor import metrics, split, study


def sample(i):
    def row(n, win):
        a = (0, 0, 0, n, 0, -1, 0)
        f = (0, 0, 0, 5 - n, 0, -1, 0)
        return {
            "stretch": ("q", a),
            "anchors": (f, a),
            "observed_sign": 1 if win else -1,
            "observed_pct": 1 if win else -1,
        }

    return {
        "origin": str(i),
        "cities": {str(n): row(n, n == 4 and i in {0, 4, 8, 14}) for n in range(1, 5)},
    }


def test_only_first_miss_in_each_chain_counts():
    z = study([sample(i) for i in range(15)], 4, False)
    assert z["events"] == 2 and z["misses"] == 4
    assert z["first"]["moving"] == "2" and z["capture"]["moving"] == "4"
    assert z["overlap"] == [["0", "0", "0"], ["15", "4", "4"], ["15", "0", "0"]]
    assert z["without_city"] == "0" and z["without_half"] == "2"


def test_diagnostic_anchor_does_not_replace_main_baseline():
    c = sample(0)["cities"]["4"]
    assert metrics(c, False)[1] == 1 and metrics(c, True)[1] == 4
    assert study([sample(0)], 4, True)["overlap"][0] == ["1", "1", "1"]
    assert study([sample(0)], 16, False)["places"] == 0


def test_ties_keep_only_common_mass():
    assert split(Fraction(1, 2), Fraction(1, 3)) == (Fraction(1, 3), Fraction(1, 6), 0)
