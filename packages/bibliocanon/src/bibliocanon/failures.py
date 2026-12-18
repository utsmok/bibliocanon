"""The failure note a source ask can carry, shared by the resolver and the store."""

from __future__ import annotations

import builtins

from bibliofabric import APIError, BibliofabricError, NetworkError, RateLimitError
from pydantic import BaseModel

_SERVER_ERROR = 500


class SourceFailure(BaseModel):
    """Why a source gave no answer for one identifier, or why part of one
    answer is missing (a non-fatal note, as when one OpenCitations Index
    route fails while the Meta row survives)."""

    source: str
    error_type: str
    message: str
    retryable: bool
    """Whether asking again later may succeed (rate limits, timeouts, server errors)."""

    @classmethod
    def of(cls, source: str, error: BaseException) -> SourceFailure:
        """Describe ``error`` raised while asking ``source``."""
        status = error.status_code if isinstance(error, BibliofabricError) else None
        retryable = isinstance(
            error, RateLimitError | NetworkError | builtins.TimeoutError
        ) or (
            isinstance(error, APIError)
            and status is not None
            and status >= _SERVER_ERROR
        )
        return cls(
            source=source,
            error_type=type(error).__name__,
            message=str(error)[:500],
            retryable=retryable,
        )


__all__ = ["SourceFailure"]
