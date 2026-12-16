import pytest

from scripts.analysis import run_city_volume_spillover as runner
from scripts.analysis.city_weekly_turnover import CITIES
from scripts.analysis.run_city_volume_spillover import decide, signals


def test_cli_writes_new_receipt_only(monkeypatch, tmp_path):
    dest = tmp_path / "receipt.json"
    monkeypatch.setattr("sys.argv", ["spillover", "--output", str(dest)])
    monkeypatch.setattr(runner, "safe_output", type(dest))
    monkeypatch.setattr(runner, "build", lambda: {"passed": False})
    runner.main()
    assert b'"passed": false' in dest.read_bytes()
    with pytest.raises(FileExistsError):
        runner.main()


def test_conflicting_donor_and_leave_one_out():
    cells = {k: {"forecast_sign": {"D": -1, "Z": -1, "B": -1}} for k in CITIES}
    cells["北京"]["forecast_sign"].update(Z=1, B=1)
    cells["成都"]["forecast_sign"].update(Z=1)
    v = signals({"cities": cells})
    assert v["B"] == 1 and v["M"] == v["Y"] == 0 and v["omit"]["北京"] == 0
    cells["扬州"]["forecast_sign"].update(D=1, Z=-1, B=1)
    v = signals({"cities": cells})
    assert v["B"] == v["N"] == 0 and v["omit"]["扬州"] == 1


@pytest.mark.parametrize("side", [-1, 1])
def test_local_acceleration_and_source_exclusion(side):
    f = dict.fromkeys("UQTD", side * 2)
    v = dict.fromkeys("BMNXY", -side)
    ticks = [1000] * 6 + [1000 + side] * 6
    assert decide(f, v, ticks)["forecast_pct"]["B"] == -side
    assert decide(f, v, [])["forecast_pct"]["X"] == side * 2
    assert decide(f, {}, [])["forecast_pct"]["B"] == side * 2
    flat = [1000 + side] * 12
    assert decide(f, v, flat)["forecast_pct"]["B"] == side * 2
    assert decide(f, v, flat)["forecast_pct"]["X"] == -side
