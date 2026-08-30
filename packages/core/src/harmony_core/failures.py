"""Failure taxonomy for analysis runs (TASKS.md phase 1).

Every run that dies emits one `analysis.failed`. That event used to carry
`error_code: "engine_error"` and `str(exc)` for every cause, so a missing key,
a rate limit, an exhausted credit balance and a genuine bug were
indistinguishable to the UI — and the raw exception text, which can carry
request URLs and key fragments, went straight to the browser.

Classification is provider-agnostic on purpose and imports no provider SDK.
It reads the exception's class name, then an HTTP status if the exception
carries one, then the message — in that order, most specific first. We talk to
several providers and they rename their exception classes freely; matching on
our own strings keeps `harmony_core` dependency-free and keeps a newly added
provider from silently landing in `engine_error`.

`retryable` says whether *re-running* could plausibly succeed. It does not
mean a retry is currently wired: retrying a run today would restart its event
sequence at 0 and collide with the first attempt on the
`(analysis_id, seq)` primary key. Retry lands with checkpoint resume.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["Failure", "classify"]


@dataclass(frozen=True)
class Failure:
    """A classified run failure, safe to serialise into `analysis.failed`."""

    code: str
    message: str
    retryable: bool


# Message is what the operator reads on the failure card, so each one says what
# happened and what to do about it. None of them interpolate the raw exception.
_BILLING = Failure(
    "provider_billing",
    "The model provider rejected the run for billing reasons — the account's "
    "credit balance is exhausted. Top it up, then re-run.",
    retryable=False,
)
_AUTH = Failure(
    "provider_auth",
    "The model or data provider rejected our credentials. Check the key in "
    "Admin → Integrations, then re-run.",
    retryable=False,
)
_RATE_LIMIT = Failure(
    "rate_limited",
    "The provider rate-limited this run. It should succeed on a later attempt.",
    retryable=True,
)
_PROVIDER_DOWN = Failure(
    "provider_down",
    "The provider was unreachable or returned a server error. This is usually "
    "transient.",
    retryable=True,
)
_DATA_MISSING = Failure(
    "data_provider_missing",
    "This run needs a market-data provider that is not configured. Add the key "
    "in Admin → Integrations, then re-run.",
    retryable=False,
)
_ENGINE = Failure(
    "engine_error",
    "The analysis engine failed unexpectedly. The run has been recorded for "
    "investigation.",
    retryable=False,
)


def _status(exc: BaseException) -> int | None:
    """Best-effort HTTP status from an SDK exception, without importing one."""
    for attr in ("status_code", "http_status", "status"):
        value = getattr(exc, attr, None)
        if isinstance(value, int) and 100 <= value < 600:
            return value
    response = getattr(exc, "response", None)
    value = getattr(response, "status_code", None)
    return value if isinstance(value, int) and 100 <= value < 600 else None


def _any(haystack: str, *needles: str) -> bool:
    return any(n in haystack for n in needles)


def classify(exc: BaseException) -> Failure:
    """Map an exception raised during a run onto the taxonomy.

    Order matters. Billing and auth are checked before rate limiting because
    providers report an exhausted balance as a 429 often enough that status
    alone would mislabel it as transient — and telling an operator to "try
    again later" when the account is out of credit is worse than saying
    nothing.
    """
    name = type(exc).__name__.lower()
    text = str(exc).lower()
    status = _status(exc)

    # Our own pre-flight: the data requirement for this instrument is unmet.
    # Raised with the provider's display name and an Admin pointer already.
    if name == "ingestionerror" or _any(
        text, "admin → integrations", "requires a", "no market-data provider"
    ):
        return _DATA_MISSING

    if _any(
        text,
        "credit balance",
        "insufficient_quota",
        "insufficient quota",
        "billing",
        "payment required",
    ) or status == 402:
        return _BILLING

    if (
        _any(name, "authentication", "permissiondenied", "forbidden")
        or _any(text, "invalid api key", "invalid x-api-key", "unauthorized",
                "invalid_api_key", "api key not valid")
        or status in (401, 403)
    ):
        return _AUTH

    if (
        "ratelimit" in name
        or _any(text, "rate limit", "rate_limit", "too many requests")
        or status == 429
    ):
        return _RATE_LIMIT

    if (
        _any(name, "connection", "timeout", "unavailable")
        or _any(text, "service unavailable", "bad gateway", "gateway timeout",
                "connection refused", "connection reset", "timed out")
        or (status is not None and status >= 500)
    ):
        return _PROVIDER_DOWN

    return _ENGINE
