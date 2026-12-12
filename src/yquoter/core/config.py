# yquoter/core/config.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Configuration loading, environment precedence, and YAML resource access."""

from importlib import resources
import os
from typing import Any, Dict, List, Optional

from dotenv import dotenv_values, find_dotenv
import yaml

from yquoter.core.exceptions import ConfigError
from yquoter.core.logger import get_logger

logger = get_logger(__name__)

_config: Optional[Dict[str, str]] = None
df_cache_path: str = ""

_DEFAULT_HOME_DIR = os.path.join(os.path.expanduser("~"), ".yquoter")


def get_newest_df_path() -> str:
    """Return the path of the most recently cached DataFrame file."""
    return df_cache_path


def modify_df_path(path: str) -> None:
    """Update the path of the most recently cached DataFrame file."""
    global df_cache_path
    df_cache_path = path
    logger.debug("Updated newest cached file path to: %s", path)


def reset_config() -> None:
    """Clear the cached configuration dictionary so it reloads on next access."""
    global _config
    _config = None


def load_config_env() -> Dict[str, str]:
    """Load configuration from ``.env`` and system environment variables.

    Precedence (highest to lowest):
        1. System environment variables (``os.environ``)
        2. Local ``.env`` file discovered from current working directory
        3. Package defaults (``~/.yquoter/cache``, ``~/.yquoter/logs``)

    Returns:
        Dictionary of resolved configuration key-value pairs.
    """
    dotenv_path = find_dotenv(usecwd=True)
    env_cfg = {
        k: v
        for k, v in (dotenv_values(dotenv_path) if dotenv_path else {}).items()
        if v is not None
    }

    # Start from defaults, layer .env, then apply os.environ last so system
    # environment variables always take highest priority.
    cfg: Dict[str, str] = {
        "CACHE_ROOT": os.path.join(_DEFAULT_HOME_DIR, "cache"),
        "LOG_ROOT": os.path.join(_DEFAULT_HOME_DIR, "logs"),
    }
    cfg.update(env_cfg)
    cfg.update(os.environ)
    return cfg


def get_config() -> Dict[str, str]:
    """Return the configuration dictionary, loading it lazily if needed."""
    global _config
    if _config is None:
        _config = load_config_env()
    return _config


def get_env_setting(key: str, default: Optional[str] = None) -> Optional[str]:
    """Read a single setting with live ``os.environ`` precedence over ``.env``.

    Checking ``os.environ`` directly first ensures runtime environment overrides
    (e.g., pytest fixtures or CLI flags) take effect even after initial load.

    Args:
        key: Setting name (e.g., ``"CACHE_ROOT"``, ``"DEEPSEEK_API_KEY"``).
        default: Fallback value if unset in both environment and ``.env``.

    Returns:
        Resolved value string or ``default``.
    """
    live = os.environ.get(key)
    if live is not None and live != "":
        return live
    return get_config().get(key, default)


def get_tushare_token() -> str:
    """Return the configured Tushare API token.

    Raises:
        ConfigError: If ``TUSHARE_TOKEN`` is not set.
    """
    token = get_env_setting("TUSHARE_TOKEN")
    if not token:
        logger.error("TUSHARE_TOKEN not set in environment variables or .env file.")
        raise ConfigError(
            "TUSHARE_TOKEN not set in .env file or system environment variables!"
        )
    return token


def get_cache_root() -> str:
    """Return the root directory for L2 disk cache files."""
    return get_env_setting("CACHE_ROOT", os.path.join(_DEFAULT_HOME_DIR, "cache")) or os.path.join(
        _DEFAULT_HOME_DIR, "cache"
    )


def get_log_root() -> str:
    """Return the root directory for optional log files."""
    return get_env_setting("LOG_ROOT", os.path.join(_DEFAULT_HOME_DIR, "logs")) or os.path.join(
        _DEFAULT_HOME_DIR, "logs"
    )


def _load_yaml_config(resource_name: str) -> Dict[str, Any]:
    """Load a YAML configuration file bundled inside ``yquoter.core.configs``.

    Args:
        resource_name: Filename such as ``"mapping.yaml"``.

    Returns:
        Parsed YAML dictionary.

    Raises:
        RuntimeError: If the resource cannot be accessed or found.
        ConfigError: If the YAML content is malformed or not a mapping.
    """
    package_name = "yquoter.core.configs"
    try:
        config_path = resources.files(package_name) / resource_name
        config_data = config_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        error_msg = (
            f"Core configuration file '{resource_name}' not found within '{package_name}'."
        )
        logger.error(error_msg)
        raise RuntimeError(error_msg) from exc
    except ImportError as exc:
        logger.error("Cannot access package resource: %s", exc)
        raise RuntimeError(f"Failed to access package '{package_name}' resources.") from exc

    try:
        config = yaml.safe_load(config_data)
    except yaml.YAMLError as exc:
        logger.error("Failed to parse YAML content in %s: %s", resource_name, exc)
        raise ConfigError(f"Configuration file '{resource_name}' is malformed.") from exc

    if not isinstance(config, dict):
        raise ConfigError(
            f"Configuration file '{resource_name}' has an invalid root format. Expected a dictionary."
        )
    return config


def load_mapping_config() -> Dict[str, Any]:
    """Load field mapping configurations from ``mapping.yaml``."""
    return _load_yaml_config("mapping.yaml")


def load_standard_config() -> Dict[str, Any]:
    """Load standard field definitions from ``standard.yaml``."""
    return _load_yaml_config("standard.yaml")


def load_dictionary_config() -> Dict[str, Any]:
    """Load report localization strings from ``dictionary.yaml``."""
    return _load_yaml_config("dictionary.yaml")


MAPPING_CONFIG: Dict[str, Any] = load_mapping_config()
STANDARD_CONFIG: Dict[str, Any] = load_standard_config()
DICTIONARY_CONFIG: Dict[str, Any] = load_dictionary_config()

REALTIME_STANDARD_FIELDS: List[str] = STANDARD_CONFIG.get(
    "YQUOTER_REALTIME_STANDARD_FIELDS", []
)
HISTORY_STANDARD_FIELDS_FULL: List[str] = STANDARD_CONFIG.get(
    "YQUOTER_HISTORY_STANDARD_FIELDS_FULL", []
)
HISTORY_STANDARD_FIELDS_BASIC: List[str] = STANDARD_CONFIG.get(
    "YQUOTER_HISTORY_STANDARD_FIELDS_BASIC", []
)

FREQ_TO_KLT: Dict[str, int] = MAPPING_CONFIG.get("FREQ_TO_KLT", {})
TUSHARE_REALTIME_MAPPING: Dict[str, str] = MAPPING_CONFIG.get("TUSHARE_REALTIME_MAPPING", {})
EASTMONEY_KLINE_MAPPING: Dict[str, str] = MAPPING_CONFIG.get("EASTMONEY_KLINE_MAPPING", {})
EASTMONEY_REALTIME_MAPPING: Dict[str, str] = MAPPING_CONFIG.get("EASTMONEY_REALTIME_MAPPING", {})
EASYMONEY_FINANCIALS_MAPPING: Dict[str, Any] = MAPPING_CONFIG.get("FINANCIAL_REPORT_MAP", {})
LOCALIZATION: Dict[str, Dict[str, str]] = DICTIONARY_CONFIG.get("LOCALIZATION", {})
