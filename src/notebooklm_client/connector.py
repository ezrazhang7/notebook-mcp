from __future__ import annotations

from collections.abc import Callable
from time import sleep
from typing import Protocol, TypeVar

from src.auth.bootstrap import PlaywrightUnavailableError
from src.auth.service import NotebookLMAuthManager

from .errors import AuthExpiredError, NotebookLMConnectorError, TransportError
from .models import ConnectorHealth, RawArtifact, RawNotebook, RawNotebookBundle, RawSource


class RawNotebookLMConnector(Protocol):
    def probe(self) -> ConnectorHealth: ...

    def list_notebooks(self) -> list[RawNotebook]: ...

    def get_notebook(self, notebook_id: str) -> RawNotebook: ...

    def list_sources(self, notebook_id: str) -> list[RawSource]: ...

    def list_artifacts(self, notebook_id: str) -> list[RawArtifact]: ...

    def get_artifact(self, notebook_id: str, artifact_id: str) -> RawArtifact: ...

    def fetch_notebook_bundle(self, notebook_id: str) -> RawNotebookBundle: ...


ConnectorResult = TypeVar(
    "ConnectorResult",
    ConnectorHealth,
    RawNotebook,
    RawArtifact,
    RawNotebookBundle,
    list[RawNotebook],
    list[RawSource],
    list[RawArtifact],
)


class FailoverNotebookLMConnector:
    def __init__(
        self,
        *,
        http_connector: RawNotebookLMConnector,
        auth_manager: NotebookLMAuthManager,
        playwright_connector: RawNotebookLMConnector | None = None,
        auto_recover_auth: bool = True,
        max_transport_retries: int = 2,
        backoff_base_seconds: float = 1.0,
    ) -> None:
        self._http_connector = http_connector
        self._auth_manager = auth_manager
        self._playwright_connector = playwright_connector
        self._auto_recover_auth = auto_recover_auth
        self._max_transport_retries = max(0, max_transport_retries)
        self._backoff_base_seconds = max(0.0, backoff_base_seconds)

    def probe(self) -> ConnectorHealth:
        return self._call_with_failover(lambda connector: connector.probe())

    def list_notebooks(self) -> list[RawNotebook]:
        return self._call_with_failover(lambda connector: connector.list_notebooks())

    def get_notebook(self, notebook_id: str) -> RawNotebook:
        return self._call_with_failover(lambda connector: connector.get_notebook(notebook_id))

    def list_sources(self, notebook_id: str) -> list[RawSource]:
        return self._call_with_failover(lambda connector: connector.list_sources(notebook_id))

    def list_artifacts(self, notebook_id: str) -> list[RawArtifact]:
        return self._call_with_failover(lambda connector: connector.list_artifacts(notebook_id))

    def get_artifact(self, notebook_id: str, artifact_id: str) -> RawArtifact:
        return self._call_with_failover(
            lambda connector: connector.get_artifact(notebook_id, artifact_id)
        )

    def fetch_notebook_bundle(self, notebook_id: str) -> RawNotebookBundle:
        return self._call_with_failover(
            lambda connector: connector.fetch_notebook_bundle(notebook_id)
        )

    def _call_with_failover(
        self,
        operation: Callable[[RawNotebookLMConnector], ConnectorResult],
    ) -> ConnectorResult:
        try:
            return self._call_with_retries(operation)
        except AuthExpiredError as exc:
            if not self._auto_recover_auth:
                raise
            self._attempt_auth_recovery(exc)
            try:
                return self._call_with_retries(operation)
            except AuthExpiredError:
                if self._playwright_connector is not None:
                    return operation(self._playwright_connector)
                raise
        except TransportError as exc:
            if self._playwright_connector is not None and exc.retryable:
                return operation(self._playwright_connector)
            raise

    def _call_with_retries(
        self,
        operation: Callable[[RawNotebookLMConnector], ConnectorResult],
    ) -> ConnectorResult:
        attempt = 0
        while True:
            try:
                return operation(self._http_connector)
            except TransportError as exc:
                if not exc.retryable or attempt >= self._max_transport_retries:
                    raise
                sleep(self._backoff_base_seconds * (2**attempt))
                attempt += 1

    def _attempt_auth_recovery(self, original_error: NotebookLMConnectorError) -> None:
        try:
            self._auth_manager.bootstrap_login()
        except (PlaywrightUnavailableError, RuntimeError) as exc:
            raise AuthExpiredError(
                "NotebookLM auth recovery failed.",
                details={
                    "original_error": original_error.code,
                    "recovery_error": str(exc),
                },
            ) from exc
