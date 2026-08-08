from __future__ import annotations

import logging
import os


def configure_logging() -> None:
    """Configure process-wide logging from NOTEBOOK_MCP_LOG_LEVEL.

    Secrets must never be logged; loggers in this codebase only emit
    request metadata, statuses, and scrubbed error summaries.
    """
    level_name = os.getenv("NOTEBOOK_MCP_LOG_LEVEL", "INFO").strip().upper()
    level = getattr(logging, level_name, None)
    if not isinstance(level, int):
        level = logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
