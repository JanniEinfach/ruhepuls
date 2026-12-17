"""Plain statistics shared by all measurements, and an honest before/after comparison."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

NEEDED_RUNS = 3  # below that we cannot know how much a value varies by itself
CERTAINTY = 2.0  # a difference must exceed the spread of both sides this many times


def percentile(ordered: Sequence[float], percent: float) -> float:
    """Percentile of an already sorted list, with interpolation between neighbours."""
    if not ordered:
        raise ValueError("no values")
    position = (len(ordered) - 1) * percent / 100
    low = math.floor(position)
    high = math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values)


def spread(values: Sequence[float]) -> float:
    """Sample standard deviation."""
    middle = mean(values)
    return math.sqrt(sum((value - middle) ** 2 for value in values) / (len(values) - 1))


def compare(before: Sequence[float], after: Sequence[float], lower_is_better: bool) -> dict[str, Any]:
    """Did something change, or is it just the usual up and down?

    `verdict` is `better`, `worse`, `same` (difference within the natural variation) or
    `too-few` (not enough runs to tell).
    """
    if not before or not after:
        raise ValueError("no values")
    first, second = mean(before), mean(after)
    change = second - first
    result = {
        "before": round(first, 3),
        "after": round(second, 3),
        "change": round(change, 3),
        "percent": round(100 * change / first, 1) if first else None,
        "runs": [len(before), len(after)],
    }
    if min(len(before), len(after)) < NEEDED_RUNS:
        return {**result, "noise": None, "verdict": "too-few"}
    noise = math.sqrt(spread(before) ** 2 / len(before) + spread(after) ** 2 / len(after))
    result["noise"] = round(CERTAINTY * noise, 3)
    if abs(change) <= CERTAINTY * noise or change == 0:
        return {**result, "verdict": "same"}
    return {**result, "verdict": "better" if (change < 0) == lower_is_better else "worse"}
