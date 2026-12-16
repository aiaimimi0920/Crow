from datetime import date, datetime, timedelta

import pytest

from scripts.analysis import run_city_shadow_panel as cli
from scripts.analysis.city_breadth_source import BANDS
from scripts.analysis.city_shadow_panel import (
    LAST,
    availability,
    current,
    pending,
    train,
)
from scripts.analysis.market_release_2026 import BEIJING
from src.analysis.six_month.contracts import add_months

AT = datetime(2026, 12, 13, 3, 35, tzinfo=BEIJING)
KEYS = ("a", "b", "c", "d")


def history():
    rows = []
    for lag in reversed(range(36)):
        origin = add_months(date(2026, 4, 12), -lag)
        rows.append(
            {
                "origin": str(origin),
                "issued_on": str(origin),
                "label_ready": str(add_months(origin, 7).replace(day=16)),
                "target_month": str(add_months(origin, 6))[:7],
                "cities": {
                    k: {
                        "forecast_pct": {"union": 1.0},
                        "warning": False,
                        "observed_sign": 1 if k != "d" else -1,
                    }
                    for k in KEYS
                },
            }
        )
    return rows


def test_all_features_and_labels_must_have_arrived_even_on_issue_day():
    early = {"observation_month": "2026-10", "input_available_at": AT.isoformat()}
    assert availability({"a": [early]}, AT) == {"a": AT.isoformat()}
    for stamp in (
        (AT + timedelta(seconds=1)).isoformat(),
        AT.replace(tzinfo=None).isoformat(),
    ):
        with pytest.raises(ValueError):
            availability({"a": [{**early, "input_available_at": stamp}]}, AT)
    with pytest.raises(ValueError, match="outside"):
        availability({"a": [early]}, AT - timedelta(days=1))
    rows = history()
    assert train(rows, KEYS).estimate(1.0, False)["p"]["risk"] == 109 / 146
    with pytest.raises(ValueError, match="consecutive"):
        train(rows + rows[-1:], KEYS)
    with pytest.raises(ValueError, match="last training"):
        train(rows[:-1], KEYS)
    day = "2026-05-12"
    rows.append(
        {
            **rows[-1],
            "origin": day,
            "issued_on": day,
            "target_month": "2026-11",
            "label_ready": "2026-12-16",
        }
    )
    with pytest.raises(ValueError, match="premature"):
        train(rows, KEYS)


def test_absent_or_stale_directory_evidence_does_not_prove_pending():
    page = {"retrieved_at": AT.isoformat(), "latest_link_day": "2026-12-11"}
    pending([page], AT)
    for pages in (
        [],
        [{**page, "latest_link_day": "2026-12-14"}],
        [{**page, "retrieved_at": (AT - timedelta(minutes=11)).isoformat()}],
    ):
        with pytest.raises(ValueError, match="directory"):
            pending(pages, AT)


def test_only_issued_features_enter_shadow_and_it_has_no_truth():
    cal = {
        add_months(LAST, -i): (AT.date(), dict.fromkeys(KEYS, 99.9 if i < 3 else 99.5))
        for i in range(6)
    }
    bands = {
        b: {m: (day, dict.fromkeys(KEYS, 100.0)) for m, (day, _) in cal.items()}
        for b in BANDS
    }
    w = current((cal, bands), {"x": KEYS}, history(), {"up": 16, "down": 0, "flat": 0})
    c = w["a"]
    assert c["training"]["through"] == "2026-04-12"
    assert c["b2"] == 109 / 146 and c["b3"] == 3 * (109 / 146) / 4
    assert c["forecast_sign"] == {"U": -1, "F": 1, "L": 1, "Q": -1}
    assert not any(key.startswith("observed") for key in c)
    cal[date(2026, 11, 1)] = (AT.date(), dict.fromkeys(KEYS, 100))
    with pytest.raises(ValueError, match="observation month"):
        current((cal, bands), {"x": KEYS}, history(), {})


class Fixed(datetime):
    @classmethod
    def now(cls, tz=None):
        return AT.astimezone(tz)


def test_record_is_exclusive_replay_is_offline_and_digest_is_mandatory(
    tmp_path, monkeypatch
):
    path = tmp_path / "shadow.json"
    monkeypatch.setattr(cli, "datetime", Fixed)
    monkeypatch.setattr(cli, "OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(cli, "RECEIPT", path)
    monkeypatch.setattr(cli, "REVISION", tmp_path / "revision.json")
    monkeypatch.setattr(cli, "safe_output", lambda name: path)
    check = {
        "status": "updated",
        "revision": {},
        "pages": [],
        "expected_observation": "2026-11",
        "updater_sha256": cli.UPDATER_SHA,
    }
    monkeypatch.setattr(cli, "probe", lambda: check)
    with pytest.raises(ValueError, match="after"):
        cli.record()
    assert not path.exists()
    check.update(status="not_found_in_checked_pages", revision=None)
    monkeypatch.setattr(
        cli,
        "build",
        lambda t, p: {
            "issued_at": t.isoformat(),
            "directory_pages": p,
            "forecast": "北京",
        },
    )
    digest = cli.record()
    with pytest.raises(FileExistsError):
        cli.record()
    monkeypatch.setattr(cli, "probe", lambda: pytest.fail("no network on verify"))
    assert cli.verify(digest)["forecast"] == "北京"
    with pytest.raises(ValueError, match="frozen input changed"):
        cli.verify("0" * 64)
    monkeypatch.setattr(cli, "build", lambda *a: {})
    with pytest.raises(ValueError, match="reproduced"):
        cli.verify(digest)
