from __future__ import annotations

import argparse
import json
from pathlib import Path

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


def main() -> int:
    configure_logging()
    parser = argparse.ArgumentParser(
        description="Sync one NotebookLM notebook into the canonical local store."
    )
    parser.add_argument("notebook_id", help="Raw NotebookLM notebook id to sync.")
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

    service = NotebookSyncService(paths=StorePaths.from_env())
    try:
        outcome = service.sync_notebook(connector, args.notebook_id)
    except NotebookLMConnectorError as error:
        print(
            json.dumps(
                scrub_payload(
                    {"ok": False, "code": error.code, "message": str(error), "details": error.details}
                ),
                indent=2,
                sort_keys=True,
            )
        )
        return 1

    payload = {
        "run": outcome.run.to_dict(),
        "failures": [failure.to_dict() for failure in outcome.failures],
    }
    print(json.dumps(scrub_payload(payload), indent=2, sort_keys=True))
    return 0 if outcome.run.status in {"success", "partial_success"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
