"""Hindsight ceiling for any monotone reversal rule; never a prediction."""

from collections import defaultdict, deque

import numpy as np


def match(edges):
    """Augment a matching; failed searches give closed, saturated components."""
    left = {}
    right = {}
    selected = set()
    blocked = np.zeros(edges.shape[1], dtype=bool)
    for root in range(len(edges)):
        seen = blocked.copy()
        parent = {}
        queue = deque([root])
        reached = {root}
        while queue:
            i = queue.popleft()
            neighbors = np.flatnonzero(edges[i] & ~seen).tolist()
            end = next((j for j in neighbors if j not in right), None)
            if end is not None:
                # Reverse the alternating path, including the unmatched root.
                while True:
                    old = left.get(i)
                    left[i], right[end] = end, i
                    if old is None:
                        break
                    end, i = old, parent[old]
                break
            for j in neighbors:
                seen[j] = True
                parent[j] = i
                reached.add(right[j])
                queue.append(right[j])
        else:
            # Every neighboring right vertex is matched inside this set.
            # Future paths cannot reach a free vertex through it.
            selected.update(reached)
            blocked = seen
    return left, selected


def dominates(low, high):
    mask = np.ones((len(low), len(high)), dtype=bool)
    for a, b in zip(low.T, high.T, strict=True):
        mask &= a[:, None] <= b[None, :]
    return mask


def certificate(scores, gains):
    if len(scores) != len(gains) or not np.isfinite(scores).all():
        raise ValueError("invalid score table")
    positive = np.flatnonzero(gains == 1)
    negative = np.flatnonzero(gains == -1)
    edges = dominates(scores[positive], scores[negative])
    matching, seeds = match(edges)
    pairs = [[int(positive[i]), int(negative[j])] for i, j in matching.items()]
    # Include all tied or dominating rows, even neutral observations.
    chosen = dominates(scores[positive[sorted(seeds)]], scores).any(axis=0)
    net = len(positive) - len(pairs)
    if gains[chosen].sum() != net:
        raise ValueError("unattained matching ceiling")
    return {
        "max_net": net,
        "pairs": pairs,
        "selected": np.flatnonzero(chosen).tolist(),
    }


def partition(rows, fields, split):
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[tuple(row[k] for k in split)].append(i)
    result = {"max_net": 0, "pairs": [], "selected": []}
    for ids in groups.values():
        x = np.array([[rows[i][a] for a in fields] for i in ids])
        y = np.array([rows[i]["net"] for i in ids])
        proof = certificate(x, y)
        result["max_net"] += proof["max_net"]
        result["pairs"].extend([ids[i], ids[j]] for i, j in proof["pairs"])
        result["selected"].extend(ids[i] for i in proof["selected"])
    return result
