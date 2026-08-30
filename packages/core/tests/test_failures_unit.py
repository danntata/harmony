from harmony_core.failures import classify


class RateLimitError(Exception):
    status_code = 429


class AuthenticationError(Exception):
    status_code = 401


class APIConnectionError(Exception):
    pass


class APITimeoutError(Exception):
    pass


def _status(code: int, message: str = "boom") -> Exception:
    return type("SdkError", (Exception,), {"status_code": code})(message)


def test_billing_beats_rate_limit_when_reported_as_429():
    """Providers report an exhausted balance as a 429 often enough that status
    alone mislabels it transient. Telling an operator to try again later when
    the account is out of credit is worse than saying nothing."""
    failure = classify(_status(429, "Your credit balance is too low"))
    assert failure.code == "provider_billing"
    assert failure.retryable is False


def test_credit_balance_message_without_a_status():
    # The shape the Anthropic bridge actually produced (PICKUP §4).
    failure = classify(Exception(
        "Your credit balance is too low to access the Anthropic API"))
    assert failure.code == "provider_billing"


def test_revoked_key_is_auth_not_engine_error():
    # The stated DoD: revoke the key, get a clean failure card.
    assert classify(AuthenticationError("invalid x-api-key")).code == "provider_auth"
    assert classify(_status(403, "forbidden")).code == "provider_auth"


def test_rate_limit_is_retryable():
    failure = classify(RateLimitError("rate limit exceeded"))
    assert failure.code == "rate_limited"
    assert failure.retryable is True


def test_transport_and_5xx_are_provider_down():
    assert classify(APIConnectionError("Connection refused")).code == "provider_down"
    assert classify(APITimeoutError("timed out")).code == "provider_down"
    assert classify(_status(503, "service unavailable")).code == "provider_down"
    assert classify(_status(502)).retryable is True


def test_unmet_data_requirement_points_at_admin():
    failure = classify(Exception(
        "EURUSD at 15m requires a Twelve Data key — Admin → Integrations."))
    assert failure.code == "data_provider_missing"
    assert failure.retryable is False


def test_unknown_failure_falls_back_to_engine_error():
    failure = classify(RuntimeError("graph stream ended without a final state"))
    assert failure.code == "engine_error"
    assert failure.retryable is False


def test_no_message_carries_the_raw_exception_text():
    """The whole point: raw exception text can carry request URLs and key
    fragments, and it used to go straight to the browser."""
    secret = "sk-ant-not-a-real-key-000111222"  # harmony:allow-secret
    for exc in (
        AuthenticationError(f"invalid x-api-key: {secret}"),
        RateLimitError(f"rate limit on {secret}"),
        RuntimeError(secret),
    ):
        assert secret not in classify(exc).message


def test_every_message_is_non_empty_and_actionable():
    for exc in (
        AuthenticationError("x"), RateLimitError("x"), APIConnectionError("x"),
        Exception("credit balance"), Exception("requires a key"), RuntimeError("x"),
    ):
        failure = classify(exc)
        assert failure.message and failure.message[0].isupper()
        assert failure.message.endswith(".")
