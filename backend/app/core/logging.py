"""Logging configuration for the AgentFlow backend."""

from __future__ import annotations

import logging


def configure_logging(log_level: str) -> None:
    """Configure consistent structured console logging for the application."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    root_logger = logging.getLogger()

    if not root_logger.handlers:
        logging.basicConfig(
            level=level,
            format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S%z",
        )
    else:
        root_logger.setLevel(level)

    logging.getLogger("uvicorn.access").setLevel(level)
