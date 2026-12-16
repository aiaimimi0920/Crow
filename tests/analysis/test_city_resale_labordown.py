"""Controls separate labour stress from an unconditional falling-market bet."""

import pytest

from scripts.analysis.city_resale_labordown import flags, opportunity, plan


@pytest.mark.parametrize(
    "large,migrant,mask",
    [
        (1, 1, "PBCD"),
        (0, 1, "PBC"),
        (1, -1, "BC"),
        (0, 0, "B"),
        (-1, -1, "B"),
        (0, -1, "B"),
    ],
)
def test_combinations(large, migrant, mask):
    assert flags(large, migrant) == flags(migrant, large) == mask


def test_skip_zero_and_same_day():
    t = "2025-04-12"
    values = {(t, str(i)): v for i, v in enumerate([-2, 0, 1])}
    tape = [(t, t, {k: {"R": cap} for (_, k), cap in values.items()})]
    release = {"period": "2025-02", "available": t, "large": 1, "migrant": 0}
    with pytest.raises(ValueError, match="unavailable"):
        plan(tape, "initial", {t: release}, values)
    release["available"] = "2025-03-12"
    events, rows = plan(tape, "initial", {t: release}, values)
    assert len(rows) == 1 and rows[0]["value"] == -0.5
    stats = opportunity(events, ["0", "1", "2"], values, {key: (-1,) for key in values})
    assert (stats["hits"], stats["down"]) == (1, 3)
