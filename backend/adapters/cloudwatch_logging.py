"""Logging adapters for local file logging and AWS CloudWatch-compatible stdout logging."""

from __future__ import annotations

import logging
from pathlib import Path

from backend.utils.logging_config import configure_logging as configure_local_logging


def configure_cloudwatch_logging(level: int | str = logging.INFO) -> logging.Logger:
    """Configure structured stdout logging captured natively by AWS Lambda and EC2 CloudWatch Logs."""
    resolved_level = (
        getattr(logging, str(level).upper(), logging.INFO) if isinstance(level, str) else level
    )
    logger = logging.getLogger("syncflow.aws")
    logger.setLevel(resolved_level)
    logger.propagate = False

    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s - %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%SZ",
    )
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)
    return logger


def configure_app_logging(
    mode: str,
    log_dir: Path,
    testing: bool = False,
    aws_log_level: str = "INFO",
) -> logging.Logger:
    """Select local rotating file logging or AWS CloudWatch stdout logging."""
    if mode.upper() == "AWS":
        return configure_cloudwatch_logging(level=aws_log_level)
    return configure_local_logging(log_dir=log_dir, testing=testing)
