from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum

_CLASSIFICATION_RANKS: dict[str, int] = {
    "internal": 0,
    "confidential": 1,
    "restricted": 2,
}


class Classification(StrEnum):
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"

    @property
    def rank(self) -> int:
        return _CLASSIFICATION_RANKS[self.value]


def max_classification(items: Iterable[Classification]) -> Classification:
    highest = Classification.INTERNAL
    for item in items:
        if item.rank > highest.rank:
            highest = item
    return highest
