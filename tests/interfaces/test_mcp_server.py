"""Tests for interfaces/mcp/server.py tool handlers (fully offline)."""

import asyncio
import json

import pytest

from tests.conftest import MockDataSource
from yquoter.interfaces.mcp.server import (
    stock_factors,
    stock_filings,
    stock_financials,
    stock_history,
    stock_max_drawdown,
    stock_news,
    stock_profile,
    stock_realtime,
    stock_realtime_batch,
    stock_report,
    stock_search,
    yquoter_status,
)
from yquoter.sources.registry import _SOURCE_REGISTRY


@pytest.fixture(autouse=True)
def _register_mcp_mock():
    _SOURCE_REGISTRY["mcp_mock"] = MockDataSource(name="mcp_mock")
    yield
    _SOURCE_REGISTRY.pop("mcp_mock", None)


class TestMCPToolHandlers:
    def test_stock_search_and_status(self):
        res_search = json.loads(asyncio.run(stock_search("AAPL", market="us", source="mcp_mock")))
        assert res_search["status"] == "ok"
        assert res_search["data"][0]["code"] == "AAPL"
        assert res_search["data_source"] == "mcp_mock"

        res_cn_static = json.loads(asyncio.run(stock_search("茅台", market="cn")))
        assert res_cn_static["status"] == "ok"
        assert res_cn_static["data"][0]["code"] == "600519"

        res_status = json.loads(asyncio.run(yquoter_status()))
        assert res_status["status"] == "ok"
        assert "mcp_mock" in res_status["data"]["available_sources"]
        assert "sec_edgar" in res_status["data"]["sources_detail"]

    def test_data_tools_route_through_dispatcher_with_provenance(self):
        async def _run():
            h = json.loads(await stock_history("cn", "MOCK", "20260501", "20260503", source="mcp_mock"))
            rt = json.loads(await stock_realtime("cn", "MOCK", source="mcp_mock"))
            rtb = json.loads(await stock_realtime_batch("cn", "A,B,C", source="mcp_mock"))
            prof = json.loads(await stock_profile("cn", "MOCK", source="mcp_mock"))
            fac = json.loads(await stock_factors("cn", "MOCK", "20260501", source="mcp_mock"))
            fin = json.loads(await stock_financials("cn", "MOCK", "20251231", source="mcp_mock"))
            fil = json.loads(await stock_filings("us", "AAPL", form_types="10-K,10-Q", source="mcp_mock"))
            news = json.loads(await stock_news("us", "AAPL", limit=5, source="mcp_mock"))
            return h, rt, rtb, prof, fac, fin, fil, news

        h, rt, rtb, prof, fac, fin, fil, news = asyncio.run(_run())
        assert h["status"] == "ok" and h["total"] == 3 and h["data_source"] == "mcp_mock"
        assert rt["status"] == "ok" and rt["total"] == 1
        assert rtb["status"] == "ok" and rtb["total"] == 3
        assert prof["status"] == "ok" and prof["data"][0]["CODE"] == "MOCK"
        assert fac["status"] == "ok" and fac["data"][0]["PE_TTM"] == 15.0
        assert fin["status"] == "ok" and fin["total"] == 1
        assert fil["status"] == "ok" and fil["data"][0]["form_type"] == "10-Q"
        assert news["status"] == "ok" and news["data"][0]["source"] == "MockWire"

    def test_report_tool_supports_html_and_custom_source(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        res = json.loads(
            asyncio.run(
                stock_report(
                    market="cn",
                    code="MOCK",
                    start="20260501",
                    end="20260503",
                    output_format="html",
                    chart_backend="svg",
                    source="mcp_mock",
                )
            )
        )
        assert res["status"] == "ok"
        assert res["format"] == "html"
        assert "<!DOCTYPE html>" in res["data"]
        assert "<svg" in res["data"]

    def test_drawdown_tool_handles_missing_full_columns_gracefully(self):
        res = json.loads(asyncio.run(stock_max_drawdown("cn", "MOCK", source="mcp_mock")))
        assert res["status"] == "error"

    def test_compat_mcp_server_module_exports_new_tools(self):
        import yquoter.mcp_server as compat_mcp
        assert callable(compat_mcp.main)
        assert callable(compat_mcp.stock_filings)
        assert callable(compat_mcp.stock_news)

    def test_create_mcp_server_registers_all_17_tools(self):
        pytest.importorskip("mcp")
        import inspect
        from yquoter.interfaces.mcp.server import create_mcp_server

        server = create_mcp_server()
        raw_tools = server.list_tools()
        tools = asyncio.run(raw_tools) if inspect.isawaitable(raw_tools) else raw_tools
        names = {t.name for t in tools}
        assert len(names) == 17
        assert {"stock_search", "yquoter_status", "stock_filings", "stock_news", "stock_report"}.issubset(names)
