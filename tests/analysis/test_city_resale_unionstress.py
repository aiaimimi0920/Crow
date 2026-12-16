import numpy as np

from scripts.analysis.city_resale_unionstress import (
    COLUMNS,
    UNION,
    episodes,
    flips,
    pressure,
)


def test_episode_gap_from_last_member_not_first():
    assert episodes([1, 6, 11, 17, 23]) == [[1, 6, 11], [17], [23]]


def test_shared_signs_and_inclusive_family_tail():
    blocks = np.zeros((2, len(COLUMNS)), dtype=int)
    blocks[:, UNION] = [1, 2]
    blocks[:, 1] = [1, -2]
    assert flips(blocks) == {"draws": 4, "union": 1, "maximum": 2}
    assert flips(blocks[:0]) == {"draws": 1, "union": 1, "maximum": 1}
    assert flips(np.tile(blocks, (11, 1))) is None


def test_joint_deletion_counts_intersection_once():
    cities = np.array([[4, -1], [0, 2]])
    monthly = np.zeros((2, len(COLUMNS)), dtype=int)
    monthly[:, UNION] = cities.sum(axis=1)
    z = pressure(monthly, cities, [[0], [1]])
    assert z["without_block"] == 2
    assert z["joint_min"] == -1
