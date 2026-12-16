"""Single-record replacement keeps the old observation and clock intact."""

from datetime import date

import pytest

from scripts.analysis.city_registered_volume import sources
from scripts.analysis.city_resale_szrefill import CITY, combine, evidence, refill


def test_replacement_is_local_and_single():
    old = sources()[CITY]
    r = evidence()
    new = refill(old, r)
    m = date(2024, 9, 1)
    assert old[m][0].indexed and not new[m][0].indexed
    assert (
        len(new[m]) == 1
        and new[m][0].units == 3810
        and new[m][0].public == date(2024, 10, 11)
    )
    assert all(v is new[k] for k, v in old.items() if k != m)
    for data, record in ((new, r), (old, {**r, "units": "3809"})):
        with pytest.raises(ValueError):
            refill(data, record)


def test_no_other_city_change_allowed():
    def row(value):
        p = {**dict.fromkeys("NJUKBST", -1), "F": value}
        return [
            {
                "origin": "2024-10-12",
                "issued_on": "2024-10-12",
                "cities": {"北京": {"forecast_pct": p}},
            }
        ]

    with pytest.raises(ValueError, match="unrelated"):
        combine(row(-1), row(1))
