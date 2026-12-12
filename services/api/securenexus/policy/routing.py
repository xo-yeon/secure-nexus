from __future__ import annotations

from enum import StrEnum

from securenexus.config import Settings
from securenexus.policy.classification import Classification


class ModelRoute(StrEnum):
    EXTERNAL = "external"
    PRIVATE = "private"
    DENY = "deny"


def route_for(c: Classification, settings: Settings) -> ModelRoute:
    if c is Classification.RESTRICTED:
        return ModelRoute.DENY

    if c is Classification.INTERNAL and settings.external_llm_enabled:
        return ModelRoute.EXTERNAL

    if settings.private_llm_available:
        return ModelRoute.PRIVATE

    return ModelRoute.DENY


def embedding_allowed(c: Classification) -> bool:
    return c is not Classification.RESTRICTED


def external_embedding_allowed(c: Classification, settings: Settings) -> bool:
    return c is Classification.INTERNAL and settings.external_embedding_enabled
