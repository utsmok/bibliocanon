"""The failure note of a source ask: its class, who acts, and what to do next."""

import builtins
import json
from typing import Any

import httpx
import pytest
from bibliofabric import (
    APIError,
    AuthError,
    BadResumptionTokenError,
    BlockedError,
    ConfigurationError,
    JsonApiUnwrapper,
    NetworkError,
    NotFoundError,
    OaiRequestError,
    QuotaExhaustedError,
    RateLimitError,
    RetiredApiError,
    TimeoutError,
    ValidationError,
    WithheldError,
)

from bibliocanon import FailureClass, FailureOwner, SourceFailure

_URL = "https://example.test/api"


def _response(status: int) -> httpx.Response:
    return httpx.Response(status, request=httpx.Request("GET", _URL))


_OK = _response(200)
_SERVER = _response(503)

# One exception per mapping rule, with and without a response status.
_ERRORS: list[tuple[BaseException, FailureClass]] = [
    (ConfigurationError("No API key set."), FailureClass.NOT_CONFIGURED),
    (
        ConfigurationError("No API key set.", response=_OK),
        FailureClass.NOT_CONFIGURED,
    ),
    (AuthError("Key rejected."), FailureClass.AUTH),
    (AuthError("Key rejected.", response=_response(403)), FailureClass.AUTH),
    (RateLimitError("Too many requests."), FailureClass.RATE_LIMIT),
    (
        RateLimitError("Too many requests.", response=_response(429)),
        FailureClass.RATE_LIMIT,
    ),
    (QuotaExhaustedError("Daily quota exhausted."), FailureClass.QUOTA),
    (QuotaExhaustedError("Daily quota exhausted.", response=_OK), FailureClass.QUOTA),
    (NetworkError("Connection refused."), FailureClass.NETWORK),
    (NetworkError("Connection refused.", response=_SERVER), FailureClass.NETWORK),
    (builtins.TimeoutError("Timed out."), FailureClass.NETWORK),
    (TimeoutError("Request timed out.", response=_response(504)), FailureClass.NETWORK),
    (NotFoundError("No such record."), FailureClass.NOT_FOUND),
    (NotFoundError("No such record.", response=_response(404)), FailureClass.NOT_FOUND),
    (WithheldError("The record is not open access."), FailureClass.WITHHELD),
    (
        WithheldError("The record is not open access.", response=_response(404)),
        FailureClass.WITHHELD,
    ),
    (BlockedError("Bot challenge."), FailureClass.BLOCKED),
    (BlockedError("Bot challenge.", response=_response(202)), FailureClass.BLOCKED),
    (RetiredApiError("The v2 API is retired."), FailureClass.CHANGED),
    (
        RetiredApiError("The v2 API is retired.", response=_response(410)),
        FailureClass.CHANGED,
    ),
    (OaiRequestError("badArgument", "oops"), FailureClass.CHANGED),
    (
        OaiRequestError("badArgument", "oops", response=_response(400)),
        FailureClass.CHANGED,
    ),
    (BadResumptionTokenError("badResumptionToken", "expired"), FailureClass.CHANGED),
    (APIError("Unexpected answer."), FailureClass.CHANGED),
    (APIError("Unexpected answer.", response=_response(418)), FailureClass.CHANGED),
    (
        ValidationError("Bad record.", raw={}, error=ValueError("x")),
        FailureClass.CHANGED,
    ),
    (
        ValidationError("Bad record.", raw={}, error=ValueError("x"), response=_OK),
        FailureClass.CHANGED,
    ),
    (RuntimeError("boom"), FailureClass.BUG),
    (KeyError("doi"), FailureClass.BUG),
]


@pytest.mark.parametrize(("error", "expected"), _ERRORS)
def test_class_of_an_exception(error: BaseException, expected: FailureClass) -> None:
    assert FailureClass.of(error) is expected
    assert SourceFailure.of("openalex", error).failure_class is expected


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (APIError("Server error.", response=_SERVER), FailureClass.UPSTREAM),
        (
            OaiRequestError("unknown", "crashed", response=_SERVER),
            FailureClass.UPSTREAM,
        ),
        # An error page instead of the JSON or XML the client reads.
        (
            APIError("API returned invalid JSON.", response=_SERVER),
            FailureClass.UPSTREAM,
        ),
    ],
)
def test_server_error_is_upstream(error: BaseException, expected: FailureClass) -> None:
    assert FailureClass.of(error) is expected


def test_unwrap_error_means_the_api_changed() -> None:
    with pytest.raises(APIError) as raised:
        JsonApiUnwrapper().results({"items": []})
    assert FailureClass.of(raised.value) is FailureClass.CHANGED


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        (("ConfigurationError", False), FailureClass.NOT_CONFIGURED),
        (("AuthError", False), FailureClass.AUTH),
        (("RateLimitError", True), FailureClass.RATE_LIMIT),
        (("QuotaExhaustedError", False), FailureClass.QUOTA),
        (("NetworkError", True), FailureClass.NETWORK),
        (("TimeoutError", True), FailureClass.NETWORK),
        (("NotFoundError", False), FailureClass.NOT_FOUND),
        (("RetiredApiError", False), FailureClass.CHANGED),
        (("ValidationError", False), FailureClass.CHANGED),
        (("APIError", True), FailureClass.UPSTREAM),
        (("APIError", False), FailureClass.CHANGED),
        (("OaiRequestError", True), FailureClass.UPSTREAM),
        (("OaiRequestError", False), FailureClass.CHANGED),
        (("RuntimeError", False), FailureClass.BUG),
        (("WithheldError", False), FailureClass.WITHHELD),
        (("BlockedError", False), FailureClass.BLOCKED),
    ],
)
def test_old_row_derives_its_class(
    stored: tuple[str, bool], expected: FailureClass
) -> None:
    error_type, retryable = stored
    row: dict[str, Any] = {
        "source": "crossref",
        "error_type": error_type,
        "message": "boom",
        "retryable": retryable,
    }
    assert SourceFailure.model_validate(row).failure_class is expected
    assert SourceFailure.model_validate_json(json.dumps(row)).failure_class is expected
    assert SourceFailure(**row).failure_class is expected
    assert SourceFailure(**row).owner is expected.owner
    assert SourceFailure(**row).next_action == expected.next_action


def test_every_class_has_an_owner_and_an_action() -> None:
    for failure_class in FailureClass:
        assert isinstance(failure_class.owner, FailureOwner)
        assert failure_class.next_action


def test_blocked_and_withheld_are_no_miss_and_no_retry() -> None:
    """A bot wall says nothing about the record, and a withheld record exists."""
    blocked = SourceFailure.of("dblp", BlockedError("Bot challenge.", response=_OK))
    withheld = SourceFailure.of(
        "europepmc", WithheldError("Not open access.", response=_response(404))
    )
    assert blocked.failure_class is FailureClass.BLOCKED
    assert withheld.failure_class is FailureClass.WITHHELD
    # A challenge served with a server status is still a challenge.
    assert (
        FailureClass.of(BlockedError("Bot challenge.", response=_SERVER))
        is FailureClass.BLOCKED
    )
    for failure in (blocked, withheld):
        assert failure.retryable is False
        assert failure.owner is FailureOwner.NONE
    assert blocked.next_action == (
        "The source refuses automated clients for this record. Ask another"
        " source or use the publisher's text-mining route."
    )
    assert withheld.next_action == (
        "The record exists and the source withholds it from this client."
        " Ask another source."
    )


def test_dump_carries_the_class_owner_and_next_action() -> None:
    failure = SourceFailure.of("openalex", AuthError("Key rejected."))
    dumped = failure.model_dump()
    assert dumped["failure_class"] is FailureClass.AUTH
    assert dumped["owner"] is FailureOwner.YOU
    assert dumped["next_action"] == FailureClass.AUTH.next_action
    # The store writes this dump as JSON.
    assert json.loads(json.dumps(dumped))["owner"] == "you"
    assert failure.model_dump(mode="json")["failure_class"] == "auth"
    loaded = SourceFailure.model_validate_json(failure.model_dump_json())
    assert loaded == failure
