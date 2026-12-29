"""The failure note a source ask can carry, shared by the resolver and the store."""

from __future__ import annotations

import builtins
from enum import StrEnum
from typing import Any

from bibliofabric import (
    APIError,
    AuthError,
    BibliofabricError,
    BlockedError,
    ConfigurationError,
    NetworkError,
    NotFoundError,
    QuotaExhaustedError,
    RateLimitError,
    ValidationError,
    WithheldError,
    exceptions,
)
from pydantic import BaseModel, computed_field, model_validator

_SERVER_ERROR = 500


class FailureOwner(StrEnum):
    """Who can resolve a failure."""

    YOU = "you"
    """The person running the library can fix it, as with a missing key or a spent quota."""
    SOURCE = "source"
    """The upstream is throttling or down, so waiting is the only fix."""
    MAINTAINERS = "maintainers"
    """We fix it: the API changed, or it is a bug."""
    NONE = "none"
    """Nothing to fix, as when a source holds no record for an identifier."""


class FailureClass(StrEnum):
    """Why a source failed, in a closed set."""

    NOT_CONFIGURED = "not-configured"
    AUTH = "auth"
    RATE_LIMIT = "rate-limit"
    QUOTA = "quota"
    NETWORK = "network"
    UPSTREAM = "upstream"
    CHANGED = "changed"
    NOT_FOUND = "not-found"
    BLOCKED = "blocked"
    WITHHELD = "withheld"
    BUG = "bug"

    @property
    def owner(self) -> FailureOwner:
        """Who can resolve a failure of this class."""
        return _NEXT_STEP[self][0]

    @property
    def next_action(self) -> str:
        """One sentence that says what to do next."""
        return _NEXT_STEP[self][1]

    @classmethod
    def of(cls, error: BaseException) -> FailureClass:
        """The class of ``error``, raised while a source was asked."""
        status = error.status_code if isinstance(error, BibliofabricError) else None
        return cls._of_type(
            type(error), upstream=status is not None and status >= _SERVER_ERROR
        )

    @classmethod
    def _of_type(
        cls, error_type: type[BaseException], *, upstream: bool
    ) -> FailureClass:
        """Map an exception class. ``upstream`` marks a server error, or a
        retryable failure of a stored row that kept no status."""
        for base, failure_class in _RULES:
            if issubclass(error_type, base):
                return failure_class
        # The rest of the APIError family means the API changed: an envelope
        # or a record lost the shape the client reads, or a version retired.
        # A server error is the only part that is the source's own fault.
        if issubclass(error_type, APIError):
            return cls.UPSTREAM if upstream else cls.CHANGED
        if issubclass(error_type, ValidationError):
            return cls.CHANGED
        return cls.BUG


_RULES: tuple[tuple[type[BaseException], FailureClass], ...] = (
    # A subclass comes before its parent. A withheld or blocked answer is
    # not a miss, so both come before the NotFoundError and APIError rules
    # their parents would match.
    (ConfigurationError, FailureClass.NOT_CONFIGURED),
    (AuthError, FailureClass.AUTH),
    (RateLimitError, FailureClass.RATE_LIMIT),
    (QuotaExhaustedError, FailureClass.QUOTA),
    (NetworkError, FailureClass.NETWORK),
    (builtins.TimeoutError, FailureClass.NETWORK),
    (WithheldError, FailureClass.WITHHELD),
    (NotFoundError, FailureClass.NOT_FOUND),
    (BlockedError, FailureClass.BLOCKED),
)

_NEXT_STEP: dict[FailureClass, tuple[FailureOwner, str]] = {
    FailureClass.NOT_CONFIGURED: (
        FailureOwner.YOU,
        "Set the credentials or settings the source needs, then ask again.",
    ),
    FailureClass.AUTH: (
        FailureOwner.YOU,
        "Check the key or token and the account's access to the source.",
    ),
    FailureClass.RATE_LIMIT: (
        FailureOwner.SOURCE,
        "Wait for the rate limit to reset, then ask again.",
    ),
    FailureClass.QUOTA: (
        FailureOwner.YOU,
        "Ask again after the quota resets, or use a key with a larger quota.",
    ),
    FailureClass.NETWORK: (
        FailureOwner.YOU,
        "Ask again, and check the connection when the source stays unreachable.",
    ),
    FailureClass.UPSTREAM: (FailureOwner.SOURCE, "Ask again later."),
    FailureClass.CHANGED: (
        FailureOwner.MAINTAINERS,
        "Run the contract monitor probes for the source and report the result.",
    ),
    FailureClass.NOT_FOUND: (
        FailureOwner.NONE,
        "Check the identifier, or ask a source that may hold the record.",
    ),
    FailureClass.BLOCKED: (
        FailureOwner.NONE,
        "The source refuses automated clients for this record. Ask another"
        " source or use the publisher's text-mining route.",
    ),
    FailureClass.WITHHELD: (
        FailureOwner.NONE,
        "The record exists and the source withholds it from this client. Ask"
        " another source.",
    ),
    FailureClass.BUG: (
        FailureOwner.MAINTAINERS,
        "Report the failure to the bibliocanon maintainers, with the message.",
    ),
}

_NAMED: dict[str, type[BaseException]] = {
    name: error
    for name, error in vars(exceptions).items()
    if isinstance(error, type) and issubclass(error, BibliofabricError)
}


def _stored_class(error_type: Any, retryable: Any) -> FailureClass:
    """The class of a failure stored before classes existed, which keeps
    only the name of its error type and ``retryable``."""
    error = _NAMED.get(error_type)
    return (
        FailureClass.BUG
        if error is None
        else FailureClass._of_type(error, upstream=retryable)
    )


class SourceFailure(BaseModel):
    """Why a source gave no answer for one identifier, or why part of one
    answer is missing (a non-fatal note, as when one OpenCitations Index
    route fails while the Meta row survives)."""

    source: str
    error_type: str
    message: str
    retryable: bool
    """Whether asking again later may succeed (rate limits, timeouts, server errors)."""
    failure_class: FailureClass
    """What kind of failure this is; it names who acts and what to do next."""

    @model_validator(mode="before")
    @classmethod
    def _derive_class(cls, data: Any) -> Any:
        """A failure stored before ``failure_class`` existed keeps only its
        error type and ``retryable``, so the class comes from those."""
        if isinstance(data, dict) and "failure_class" not in data:
            return {
                **data,
                "failure_class": _stored_class(
                    data.get("error_type"), data.get("retryable")
                ),
            }
        return data

    @computed_field
    @property
    def owner(self) -> FailureOwner:
        """Who can resolve the failure."""
        return self.failure_class.owner

    @computed_field
    @property
    def next_action(self) -> str:
        """One sentence that says what to do next."""
        return self.failure_class.next_action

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
            failure_class=FailureClass.of(error),
        )


__all__ = ["FailureClass", "FailureOwner", "SourceFailure"]
