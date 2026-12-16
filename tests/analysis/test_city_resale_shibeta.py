"""Covariances are centered, integer, and a single leveraged quarter cannot qualify."""

from scripts.analysis.city_resale_shibeta import grade, stability


def test_outlier():
    assert stability([0, 0, 0, 100], [0, 0, 0, -1]) == [-300, 0]
    assert grade(None, "k")["missing"]
    assert grade(([1] * 13, {}), "k")["missing"]


def test_relative_only():
    x = list(range(13))
    speeds = {str(i): x[:-1] for i in range(8)}
    speeds["k"] = [10] * 12
    z = grade((x, speeds), "k")
    assert z["actions"] == "PBD"
    assert z["raw_cov"] == [0, 0]
    assert z["peers"] == 8
