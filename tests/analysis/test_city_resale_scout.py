import numpy as np

from scripts.analysis.city_resale_scout import Fold, advance, votes


def test_outside_must_survive_best_six():
    f = Fold({"a": "abc", "b": "def", "c": "ghi"}, "c")
    assert set(f.groups) == {"a", "b"}
    cells = {k: {"eligible": 1, "observed_sign": -1} for k in "abcdef"}

    def push(x):
        f.mature(cells, {"a": np.array([x]), "b": np.array([1])})

    for x in (0, -1, 0, 0, 0, 0, -1):
        push(x)
    assert not f.select()["a"][0][0] and f.select()["a"][1][0]
    push(-1)
    assert f.select()["a"][0][0] and not f.select()["b"][1][0]


def test_no_same_day_labels():
    class Probe:
        n = 0

        def mature(self, cells, signals):
            self.n += 1

    fold = Probe()
    clock = {
        k: {"issued_on": "2020-12-12", "label_ready": "2020-12-" + k}
        for k in ("11", "12", "13")
    }
    hist = [{"origin": k, "cities": {}} for k in clock]
    assert advance(clock, hist, [None] * 3, {"x": fold}, 0, 2) == fold.n == 1


def test_majority_is_strict_and_equal_group_weight_differs():
    now = {"a": np.array([-1, -1, -1]), "b": np.array([1])}
    pool = {k: (v != 0, v != 0) for k, v in now.items()}
    p, z = votes(pool, 1, now, now)
    assert z["a"] == [3, 3] and p["B"] and not p["E"] and not p["R"]
    assert not any(votes({}, 1, now, now)[0].values())
