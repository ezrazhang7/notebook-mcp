from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from src.auth.scrub import scrub_payload
from src.auth.service import NotebookLMAuthManager
from src.notebooklm_client.connector import FailoverNotebookLMConnector
from src.notebooklm_client.endpoints import ensure_endpoint_config, load_endpoint_config
from src.notebooklm_client.errors import NotebookLMConnectorError
from src.notebooklm_client.http_connector import NotebookLMHttpConnector
from src.notebooklm_client.playwright_connector import PlaywrightNotebookLMConnector
from src.runtime_logging import configure_logging
from src.store.settings import StorePaths
from src.sync.service import NotebookSyncService


def _error_payload(error: NotebookLMConnectorError) -> dict[str, Any]:
    return {"ok": False, "code": error.code, "message": str(error), "details": error.details}


def resolve_notebook_ids(connector: Any, notebook_id: str | None, sync_all: bool) -> list[str]:
    """Resolve the notebook ids to sync: the explicit id, or every listed notebook."""
    if sync_all:
        return [notebook.raw_id for notebook in connector.list_notebooks()]
    if notebook_id is None:
        raise ValueError("notebook_id is required when sync_all is false")
    return [notebook_id]


def main() -> int:
    configure_logging()
    parser = argparse.ArgumentParser(
        description="Sync NotebookLM notebooks into the canonical local store."
    )
    parser.add_argument("notebook_id", nargs="?", help="Raw NotebookLM notebook id to sync.")
    parser.add_argument(
        "--all",
        action="store_true",
        dest="sync_all",
        help="Sync every notebook visible to the authenticated session instead of one id.",
    )
    parser.add_argument("--endpoint-config", help="Path to a NotebookLM endpoint config JSON file.")
    parser.add_argument(
        "--playwright-fallback",
        action="store_true",
        help="Fall back to a browser-backed request when the HTTP connector fails.",
    )
    parser.add_argument(
        "--auto-recover-auth",
        action="store_true",
        help="Attempt a browser login bootstrap when the saved session is rejected.",
    )
    args = parser.parse_args()
    if bool(args.notebook_id) == args.sync_all:
        parser.error("Provide exactly one of: a notebook_id, or --all.")

    auth_manager = NotebookLMAuthManager()
    validation = auth_manager.validate_session()
    if not validation.ok:
        print(json.dumps(scrub_payload(validation.__dict__), indent=2, sort_keys=True))
        print("Run `python -m src.auth.cli login` first.")
        return 1

    if args.endpoint_config:
        config = load_endpoint_config(Path(args.endpoint_config))
        if config is None:
            print(f"Endpoint config not found: {args.endpoint_config}")
            return 1
    else:
        config = ensure_endpoint_config()
    if config.source_kind == "default_template":
        print(
            "WARNING: using the repository's default endpoint template, which contains "
            "unverified guesses. Run `python -m src.auth.cli discover-endpoints` to capture "
            "live endpoints from an authenticated browser session."
        )

    http_connector = NotebookLMHttpConnector(
        auth_manager=auth_manager,
        endpoints=config.endpoints,
        base_url=config.base_url,
    )
    playwright_connector = None
    if args.playwright_fallback:
        playwright_connector = PlaywrightNotebookLMConnector(
            auth_manager=auth_manager,
            endpoints=config.endpoints,
            base_url=config.base_url,
        )
    connector = FailoverNotebookLMConnector(
        http_connector=http_connector,
        auth_manager=auth_manager,
        playwright_connector=playwright_connector,
        auto_recover_auth=args.auto_recover_auth,
    )

    try:
        notebook_ids = resolve_notebook_ids(connector, args.notebook_id, args.sync_all)
    except NotebookLMConnectorError as error:
        print(json.dumps(scrub_payload(_error_payload(error)), indent=2, sort_keys=True))
        return 1
    if not notebook_ids:
        print(json.dumps({"message": "No notebooks found.", "runs": []}, indent=2, sort_keys=True))
        return 0

    service = NotebookSyncService(paths=StorePaths.from_env())
    results: list[dict[str, Any]] = []
    exit_code = 0
    for notebook_id in notebook_ids:
        try:
            outcome = service.sync_notebook(connector, notebook_id)
        except NotebookLMConnectorError as error:
            results.append({"notebook_id": notebook_id, **_error_payload(error)})
            exit_code = 1
            continue
        results.append(
            {
                "run": outcome.run.to_dict(),
                "failures": [failure.to_dict() for failure in outcome.failures],
            }
        )
        if outcome.run.status not in {"success", "partial_success"}:
            exit_code = 1

    payload: dict[str, Any] = {"runs": results} if args.sync_all else results[0]
    print(json.dumps(scrub_payload(payload), indent=2, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
