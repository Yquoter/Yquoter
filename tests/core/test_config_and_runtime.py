"""Tests for core/config.py, core/logger.py, and core/runtime.py."""

import logging
import sys
import time

import pytest

from yquoter.core.config import (
    EASTMONEY_KLINE_MAPPING,
    get_env_setting,
    load_config_env,
    reset_config,
)
from yquoter.core.logger import get_logger, setup_logging
from yquoter.core.runtime import TokenBucketRateLimiter, run_async


class TestConfigPrecedence:
    def test_os_environ_overrides_dotenv(self, tmp_path, monkeypatch):
        dotenv_file = tmp_path / ".env"
        dotenv_file.write_text("CACHE_ROOT=/from/dotenv\nCUSTOM_KEY=from_dotenv\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("CUSTOM_KEY", "from_os_env")
        reset_config()

        cfg = load_config_env()
        assert cfg["CUSTOM_KEY"] == "from_os_env"
        assert get_env_setting("CUSTOM_KEY") == "from_os_env"

    def test_eastmoney_kline_amplitude_mapping_matches_standard(self):
        assert EASTMONEY_KLINE_MAPPING["f58"] == "amplitude%"


class TestLoggerSafety:
    def test_setup_logging_never_attaches_stdout_handler(self):
        pkg_logger = setup_logging(level=logging.WARNING)
        for handler in pkg_logger.handlers:
            if isinstance(handler, logging.StreamHandler) and not isinstance(handler, logging.FileHandler):
                assert handler.stream is sys.stderr

    def test_child_logger_does_not_create_files_in_cwd(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        child = get_logger("yquoter.test_silent_child")
        child.info("test message")
        assert not (tmp_path / ".log").exists()


class TestRuntime:
    def test_run_async_executes_coroutine(self):
        async def _compute():
            return 21 * 2

        assert run_async(_compute()) == 42

    def test_token_bucket_rate_limiter_enforces_rate(self):
        limiter = TokenBucketRateLimiter(rate_per_second=50.0, capacity=1.0)
        t0 = time.monotonic()
        limiter.acquire()
        limiter.acquire()
        elapsed = time.monotonic() - t0
        assert elapsed >= 0.015

    def test_token_bucket_rejects_non_positive_rate(self):
        with pytest.raises(ValueError):
            TokenBucketRateLimiter(rate_per_second=0)
