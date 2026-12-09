"""Compare native MySQL JSON values while preserving exact non-float fields."""

import math


def equivalent(left, right):
    if type(left) is float and type(right) is float:
        return math.isclose(left, right, rel_tol=1e-12, abs_tol=1e-12)
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(
            equivalent(left[key], right[key]) for key in left
        )
    if isinstance(left, list):
        return len(left) == len(right) and all(equivalent(a, b) for a, b in zip(left, right))
    return left == right


def same_memory(left, right):
    if left is None:
        return False
    actual, expected = left.model_dump(), right.model_dump()
    for key in ("created_at", "updated_at"):
        if not math.isclose(actual.pop(key), expected.pop(key), rel_tol=0, abs_tol=1e-6):
            return False
    return actual == expected
