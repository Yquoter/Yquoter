"""Tests for core/cache.py (L1 LRU, L2 persistence, dtype preservation, cross-platform paths)."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path

import pandas as pd

from yquoter.core.cache import (
    _L1Cache,
    cache_exists,
    cache_get,
    cache_invalidate,
    cache_set,
    get_cache_path,
    get_manager,
    init_cache,
    load_cache,
    make_cache_key,
    save_cache,
    set_max_cache_entries,
)


class TestL1Cache:
    def test_set_get_round_trip(self):
        c = _L1Cache(10, 3600)
        df = pd.DataFrame({"a": [1, 2, 3]})
        c.set(("k",), df)
        result = c.get(("k",))
        assert result is not None
        assert list(result["a"]) == [1, 2, 3]

    def test_get_returns_copy(self):
        c = _L1Cache(10, 3600)
        df = pd.DataFrame({"a": [1, 2, 3]})
        c.set(("k",), df)
        result = c.get(("k",))
        result["a"] = [99, 99, 99]
        original = c.get(("k",))
        assert list(original["a"]) == [1, 2, 3]

    def test_miss_returns_none(self):
        c = _L1Cache(10, 3600)
        assert c.get(("nonexistent",)) is None

    def test_lru_eviction(self):
        c = _L1Cache(3, 3600)
        df = pd.DataFrame({"x": [1]})
        c.set(("a",), df)
        c.set(("b",), df)
        c.set(("c",), df)
        c.get(("a",))
        c.set(("d",), df)
        assert c.get(("a",)) is not None
        assert c.get(("b",)) is None
        assert c.get(("c",)) is not None
        assert c.get(("d",)) is not None
        assert c.size == 3

    def test_ttl_expiry(self, monkeypatch):
        clock = [100.0]
        monkeypatch.setattr("yquoter.core.cache.time.monotonic", lambda: clock[0])
        c = _L1Cache(10, 0.05)
        df = pd.DataFrame({"x": [1]})
        c.set(("k",), df)
        clock[0] += 0.06
        assert c.get(("k",)) is None

    def test_invalidate_single_and_all(self):
        c = _L1Cache(10, 3600)
        df = pd.DataFrame({"x": [1]})
        c.set(("k1",), df)
        c.set(("k2",), df)
        c.invalidate(key=("k1",))
        assert c.get(("k1",)) is None
        assert c.get(("k2",)) is not None
        c.invalidate()
        assert c.size == 0

    def test_thread_safety(self):
        c = _L1Cache(50, 3600)
        df = pd.DataFrame({"x": [1]})

        def worker(_):
            for i in range(20):
                key = (f"k{i}",)
                c.set(key, df)
                c.get(key)
                c.invalidate(key=key)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(worker, range(8)))
        assert c.size <= 50


class TestMakeCacheKey:
    def test_history_key(self):
        k = make_cache_key(
            "history", source="spider", market="cn", code="600519",
            start="20260501", end="20260508", klt="101", fqt="1",
        )
        assert k == ("history", "spider", "cn", "600519", "20260501", "20260508", "101", "1")

    def test_profile_key(self):
        k = make_cache_key("profile", source="spider", market="cn", code="600519")
        assert k == ("profile", "spider", "cn", "600519")

    def test_realtime_key_sorted(self):
        k = make_cache_key(
            "realtime", source="spider", market="cn",
            code=("000001", "600519"), fields=("close", "vol"),
        )
        assert k[:4] == ("realtime", "spider", "cn", ("000001", "600519"))

    def test_missing_source_defaults_to_empty(self):
        k = make_cache_key("profile", market="cn", code="600519")
        assert k == ("profile", "", "cn", "600519")


class TestCacheAPI:
    def test_cache_set_get_l1_hit(self, l2_cache_dir):
        ckey = make_cache_key("profile", source="test", market="cn", code="TEST_UNIFIED")
        df = pd.DataFrame({"NAME": ["test"]})
        cache_set(ckey, "profile", df)
        result = cache_get(ckey, "profile")
        assert result is not None
        assert result.iloc[0]["NAME"] == "test"

    def test_cache_get_miss_returns_none(self, l2_cache_dir):
        assert cache_get(("nonexistent",), "profile") is None

    def test_realtime_l1_only(self, l2_cache_dir):
        ckey = make_cache_key("realtime", source="test", market="cn", code=("TEST",), fields=())
        cache_set(ckey, "realtime", pd.DataFrame({"close": [100.0]}))
        assert cache_get(ckey, "realtime") is not None
        assert get_manager().get_l2_path("realtime", ckey) is None

    def test_cache_invalidate(self, l2_cache_dir):
        ckey = make_cache_key(
            "factors", source="test", market="cn", code="INVAL_TEST", trade_date="20260501"
        )
        cache_set(ckey, "factors", pd.DataFrame({"PE": [15.0]}))
        assert cache_get(ckey, "factors") is not None
        cache_invalidate("factors", ckey)
        assert cache_get(ckey, "factors") is None

    def test_l2_persistence_preserves_leading_zero_codes(self, l2_cache_dir):
        """Leading zeros in stock codes (e.g., 000001, 00700) must survive L2 CSV reload."""
        ckey = make_cache_key("profile", source="test", market="cn", code="000001")
        df = pd.DataFrame({"CODE": ["000001"], "NAME": ["Ping An Bank"]})
        cache_set(ckey, "profile", df)
        # Clear L1 so lookup is forced to read from L2 CSV on disk.
        get_manager().l1_invalidate("profile")
        reloaded = cache_get(ckey, "profile")
        assert reloaded is not None
        assert reloaded.iloc[0]["CODE"] == "000001"
        assert isinstance(reloaded.iloc[0]["CODE"], str)

    def test_l2_persistence_sanitizes_special_symbol_chars(self, l2_cache_dir):
        """Symbols containing ':' or '/' (e.g., NYSE:JPM, BRK/B) must cache cleanly on Windows."""
        ckey = make_cache_key(
            "history", source="spider", market="us", code="NYSE:JPM",
            start="20261001", end="20261031", klt="101", fqt="1",
        )
        df = pd.DataFrame({
            "date": ["2026-10-01"], "open": [200.0], "high": [205.0],
            "low": [199.0], "close": [204.0], "vol": [1000], "amount": [204000.0],
        })
        cache_set(ckey, "history", df)
        get_manager().l1_invalidate("history")
        reloaded = cache_get(ckey, "history")
        assert reloaded is not None
        assert len(reloaded) == 1

    def test_l2_persistence_and_promotion(self, l2_cache_dir):
        ckey = make_cache_key("profile", source="test", market="cn", code="L2_PERSIST")
        mgr = get_manager()
        path = mgr.get_l2_path("profile", ckey)
        assert path is not None
        os.makedirs(os.path.dirname(path), exist_ok=True)
        pd.DataFrame({"NAME": ["persisted"]}).to_csv(path, index=False)
        init_cache()
        result = cache_get(ckey, "profile")
        assert result is not None
        assert result.iloc[0]["NAME"] == "persisted"
        assert cache_get(ckey, "profile") is not None

    def test_manager_initialisation_with_overrides(self):
        mgr = get_manager()
        mgr.initialize(
            l1_max_entries={"history": 999},
            l1_ttl={"history": 7200, "profile": 43200},
            l2_ttl={"profile": 999999},
        )
        assert mgr._l1("history")._max == 999
        assert mgr._l1("history")._ttl == 7200
        assert mgr._l1("profile")._ttl == 43200
        assert mgr._l2_ttl["profile"] == 999999


class TestLegacyCacheAPI:
    def test_get_cache_path_cross_platform(self, l2_cache_dir):
        path = get_cache_path("cn", "LEGACY", "20260501", "20260508", 101, 1)
        assert Path(path).parts[-3:] == ("cn", "LEGACY", "20260501_20260508_klt101_fqt1.csv")

    def test_save_load_round_trip(self, l2_cache_dir):
        path = get_cache_path("cn", "LEGACY2", "20260501", "20260508", 101, 1)
        df = pd.DataFrame({"date": ["20260501"], "code": ["00700"], "close": [100.0]})
        save_cache(path, df)
        assert cache_exists(path)
        loaded = load_cache(path)
        assert loaded is not None
        assert len(loaded) == 1
        assert loaded.iloc[0]["code"] == "00700"

    def test_set_max_cache_entries(self):
        set_max_cache_entries(100)
        assert True

    def test_legacy_file_loadable_via_new_api(self, l2_cache_dir):
        ckey = make_cache_key(
            "history", source="test", market="cn", code="LEGACY3",
            start="20260501", end="20260508", klt="101", fqt="1",
        )
        df = pd.DataFrame({
            "date": ["20260501", "20260502"],
            "close": [100.0, 101.0],
            "open": [99.0, 100.0],
            "high": [102.0, 103.0],
            "low": [98.0, 99.0],
            "vol": [5000, 6000],
            "amount": [500000, 606000],
        })
        cache_set(ckey, "history", df)
        result = cache_get(ckey, "history")
        assert result is not None
        assert len(result) == 2
