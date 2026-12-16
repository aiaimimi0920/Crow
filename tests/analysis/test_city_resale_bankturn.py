import pytest

from scripts.analysis.run_city_resale_bankturn import decide, first, replay


@pytest.mark.parametrize(
    ("month", "sign", "arm"),
    [
        ("2021-12", 1, "F"),
        ("2021-12", -1, "S"),
        ("2021-11", 1, "X"),
        ("2022-01", 1, "X"),
    ],
)
def test_only_consecutive_new_reports(month, sign, arm):
    now = {"month": "2022-01", "sign": -1, "tick": 1001}
    f = decide(2, {"month": month, "sign": sign}, now)
    assert f[arm] == f["L"] == -1 and f["B"] == 2
    assert (f["C"] == -1) == (arm != "X")
    assert (f["T"] == 1) == (arm == "F")
    assert sum(f[k] != 2 for k in "FSX") == 1
    assert decide(2, None, now)["X"] == -1


def test_missing_or_excluded_signal_interrupts_turn():
    def window(i):
        t = f"2022-0{i}-12"
        return {
            "issued_on": t,
            "origin": t,
            "cities": {"武汉": {"forecast_pct": {"N": 1, "U": 1}, "observed_sign": 1}},
        }

    windows = [window(i) for i in (4, 5, 6)]

    def report(i):
        return {
            **window(i),
            "issued": window(i)["origin"],
            "month": f"2022-0{i - 2}",
            "tick": 999,
            "public_by": f"2022-0{i}-11",
            "sign": -1 if i == 6 else 1,
            "mismatch": i == 5,
        }

    local = {"武汉": {"ledger": [report(i) for i in (4, 5, 6)]}}
    assert replay(windows, local, False)[1][0]["type"] == "F"
    assert replay(windows, local, True)[1][0]["type"] == "X"
    with pytest.raises(ValueError, match="nonconsecutive"):
        replay(windows[::2], local, True)
    local["武汉"]["ledger"][-1]["public_by"] = "2022-06-12"
    with pytest.raises(ValueError, match="late"):
        replay(windows, local, False)


def test_same_report_across_stages():
    early = {
        "city": "北京",
        "issued": "2021-06-12",
        "month": "2021-04",
        "type": "F",
        "gain": -1,
    }
    late = {**early, "issued": "2021-06-16", "gain": 1}
    assert first([{"actions": [late]}, {"actions": [early]}]) == [early]
