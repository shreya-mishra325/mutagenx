"""Behavioral relations on ordered (original, mutant) verdict pairs."""

from typing import Literal

Relation = Literal[
    "same",
    "flip",
    "positive_to_negative",
    "negative_to_positive",
    "always_positive",
    "always_negative",
]

_ALLOWED_PAIRS: dict[Relation, frozenset[tuple[bool, bool]]] = {
    "same": frozenset({(False, False), (True, True)}),
    "flip": frozenset({(False, True), (True, False)}),
    "positive_to_negative": frozenset({(True, False)}),
    "negative_to_positive": frozenset({(False, True)}),
    "always_positive": frozenset({(True, True)}),
    "always_negative": frozenset({(False, False)}),
}


def validate_relation(relation: Relation) -> None:
    """Raise ValueError for an unsupported contract name."""
    if not isinstance(relation, str) or relation not in _ALLOWED_PAIRS:
        raise ValueError(f"unsupported relation: {relation!r}")


def evaluate_relation(
    relation: Relation, before: bool | None, after: bool | None
) -> bool | None:
    """Return whether the pair is permitted, or None for an abstention."""
    validate_relation(relation)
    # Integers compare and hash like booleans, including inside tuple keys.
    for verdict in (before, after):
        if verdict is not None and type(verdict) is not bool:
            raise TypeError("detector must return bool or None")
    if before is None or after is None:
        return None
    return (before, after) in _ALLOWED_PAIRS[relation]
