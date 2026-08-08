from __future__ import annotations

import io
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from src.notebooklm_client.connector import FailoverNotebookLMConnector
from src.notebooklm_client.errors import TransportError
from src.notebooklm_client.http_connector import NotebookLMHttpConnector
from src.notebooklm_client.models import ConnectorHealth


class RateLimitClassificationTests(unittest.TestCase):
    def test_http_429_is_a_retryable_transport_error(self) -> None:
        connector = NotebookLMHttpConnector.__new__(NotebookLMHttpConnector)
        error = HTTPError(
            url="https://notebooklm.google.com/api/notebooks",
            code=429,
            msg="Too Many Requests",
            hdrs={"Retry-After": "7"},  # type: ignore[arg-type]
            fp=io.BytesIO(b""),
        )
        with self.assertRaises(TransportError) as caught:
            connector._raise_for_http_error(error)

        self.assertTrue(caught.exception.retryable)
        self.assertEqual(caught.exception.details.get("status_code"), 429)


class FlakyThenHealthyConnector:
    def __init__(self, failures_before_success: int) -> None:
        self.calls = 0
        self._failures_before_success = failures_before_success

    def probe(self) -> ConnectorHealth:
        self.calls += 1
        if self.calls <= self._failures_before_success:
            raise TransportError("Temporarily unavailable.", retryable=True)
        return ConnectorHealth(ok=True, transport="http", message="ok")


class RetryBackoffTests(unittest.TestCase):
    def test_retryable_transport_errors_are_retried_with_backoff(self) -> None:
        flaky = FlakyThenHealthyConnector(failures_before_success=2)
        connector = FailoverNotebookLMConnector(
            http_connector=flaky,  # type: ignore[arg-type]
            auth_manager=None,  # type: ignore[arg-type]
            max_transport_retries=2,
            backoff_base_seconds=0.0,
        )
        with patch("src.notebooklm_client.connector.sleep") as mocked_sleep:
            health = connector.probe()

        self.assertTrue(health.ok)
        self.assertEqual(flaky.calls, 3)
        self.assertEqual(mocked_sleep.call_count, 2)

    def test_retries_are_bounded(self) -> None:
        flaky = FlakyThenHealthyConnector(failures_before_success=10)
        connector = FailoverNotebookLMConnector(
            http_connector=flaky,  # type: ignore[arg-type]
            auth_manager=None,  # type: ignore[arg-type]
            max_transport_retries=2,
            backoff_base_seconds=0.0,
        )
        with patch("src.notebooklm_client.connector.sleep"):
            with self.assertRaises(TransportError):
                connector.probe()

        self.assertEqual(flaky.calls, 3)


if __name__ == "__main__":
    unittest.main()
