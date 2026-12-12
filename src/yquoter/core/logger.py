# yquoter/core/logger.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Logging utilities for Yquoter.

Console output is strictly directed to ``sys.stderr`` so library logs never
corrupt stdout protocols (such as MCP JSON-RPC stdio or CLI ``--json`` output).
File logging is opt-in so importing ``yquoter`` never pollutes the caller's
working directory with empty log directories.
"""

import logging
import os
import sys
from typing import Optional, Union

_PACKAGE_LOGGER_NAME = "yquoter"


def setup_logging(
    level: Union[int, str] = logging.WARNING,
    enable_file: bool = False,
    log_dir: Optional[str] = None,
) -> logging.Logger:
    """Configure the root ``yquoter`` package logger.

    Args:
        level: Minimum severity level for console output on ``sys.stderr``.
            Defaults to ``logging.WARNING``.
        enable_file: Whether to attach a file handler writing INFO+ logs.
            Can also be enabled via ``YQUOTER_LOG_TO_FILE=1``.
        log_dir: Optional directory for log files when ``enable_file`` is True.
            Defaults to ``LOG_ROOT`` env var or ``~/.yquoter/logs``.

    Returns:
        The configured ``yquoter`` package logger.
    """
    pkg_logger = logging.getLogger(_PACKAGE_LOGGER_NAME)
    pkg_logger.setLevel(logging.DEBUG)

    # Ensure a single stderr handler is attached rather than duplicating.
    has_stream = any(
        isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
        for h in pkg_logger.handlers
    )
    if not has_stream:
        stderr_handler = logging.StreamHandler(sys.stderr)
        stderr_handler.setLevel(level)
        stderr_handler.setFormatter(
            logging.Formatter(
                "%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        pkg_logger.addHandler(stderr_handler)
    else:
        for h in pkg_logger.handlers:
            if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler):
                h.setLevel(level)

    should_log_file = enable_file or os.getenv("YQUOTER_LOG_TO_FILE", "").lower() in (
        "1",
        "true",
        "yes",
    )
    if should_log_file:
        enable_file_logging(log_dir=log_dir)

    return pkg_logger


def enable_file_logging(
    log_dir: Optional[str] = None,
    level: Union[int, str] = logging.INFO,
) -> str:
    """Attach a UTF-8 file handler to the ``yquoter`` package logger.

    Args:
        log_dir: Directory where ``yquoter.log`` will be written. Defaults to
            ``LOG_ROOT`` environment variable or ``~/.yquoter/logs``.
        level: Minimum severity level written to the file.

    Returns:
        Full path to the log file.
    """
    target_dir = log_dir or os.getenv(
        "LOG_ROOT",
        os.path.join(os.path.expanduser("~"), ".yquoter", "logs"),
    )
    os.makedirs(target_dir, exist_ok=True)
    log_path = os.path.join(target_dir, "yquoter.log")

    pkg_logger = logging.getLogger(_PACKAGE_LOGGER_NAME)
    for h in pkg_logger.handlers:
        if isinstance(h, logging.FileHandler) and os.path.abspath(h.baseFilename) == os.path.abspath(log_path):
            h.setLevel(level)
            return log_path

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setLevel(level)
    file_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    pkg_logger.addHandler(file_handler)
    return log_path


def get_logger(
    name: Optional[str] = None,
    level: Union[int, str] = logging.INFO,
) -> logging.Logger:
    """Return a module-specific logger that propagates to the package logger.

    Child loggers do not attach their own ``stdout`` or file handlers; instead
    they propagate to the ``yquoter`` logger configured via :func:`setup_logging`,
    keeping MCP/CLI stdio streams clean and avoiding unexpected disk writes.

    Args:
        name: Logger name, typically ``__name__``.
        level: Logger severity level. Defaults to ``logging.INFO``.

    Returns:
        Configured :class:`logging.Logger` instance.

    Raises:
        ValueError: If ``name`` is ``None`` or empty.
    """
    if not name:
        raise ValueError("Logger name is required.")

    logger = logging.getLogger(name)
    logger.setLevel(level)
    # Attach NullHandler on the package logger if setup_logging wasn't called yet.
    pkg_logger = logging.getLogger(_PACKAGE_LOGGER_NAME)
    if not pkg_logger.handlers:
        pkg_logger.addHandler(logging.NullHandler())
    return logger
