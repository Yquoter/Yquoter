"""Tests for llm/gateway.py and llm/prompts.py."""

import pytest

from yquoter.core.config import reset_config
from yquoter.llm.gateway import (
    LLMGateway,
    LLMNotAvailableError,
    _REGISTERED_PROVIDERS,
    _build_chat_url,
    normalize_provider_name,
)
from yquoter.llm.prompts import get_analysis_prompt


class TestProviderNormalizationAndUrls:
    def test_aliases(self):
        assert normalize_provider_name("ChatGPT") == "openai"
        assert normalize_provider_name("Anthropic") == "claude"
        assert normalize_provider_name("Google-Gemini") == "gemini"
        assert normalize_provider_name("Tongyi") == "qwen"
        assert normalize_provider_name("unknown") is None

    def test_build_chat_url_deduplicates_version_segment(self):
        assert (
            _build_chat_url("https://dashscope.aliyuncs.com/compatible-mode/v1", "/v1/chat/completions")
            == "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
        )
        assert (
            _build_chat_url("https://api.deepseek.com", "/v1/chat/completions")
            == "https://api.deepseek.com/v1/chat/completions"
        )

    def test_default_api_bases_are_valid_vendor_domains(self):
        by_name = {p.name: p for p in _REGISTERED_PROVIDERS}
        assert "anthropic.com" in by_name["claude"].default_api_base
        assert "googleapis.com" in by_name["gemini"].default_api_base
        assert "dashscope.aliyuncs.com" in by_name["qwen"].default_api_base
        assert "moonshot.cn" in by_name["kimi"].default_api_base
        assert all(p.model_env is not None for p in _REGISTERED_PROVIDERS)


class TestLLMGatewayBehavior:
    def test_model_env_override_and_fallback(self, monkeypatch):
        for p in _REGISTERED_PROVIDERS:
            monkeypatch.delenv(p.api_key_env, raising=False)
        monkeypatch.setenv("DEEPSEEK_API_KEY", "test-ds-key")
        monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-reasoner")
        monkeypatch.setenv("OPENAI_API_KEY", "test-oa-key")
        reset_config()

        gw = LLMGateway()
        assert gw.is_available()
        providers = gw.list_providers()
        assert providers[0]["name"] == "deepseek"
        assert providers[0]["model"] == "deepseek-reasoner"

        calls = []

        def fake_call(provider, **kwargs):
            calls.append(provider.name)
            if provider.name == "deepseek":
                raise RuntimeError("transient error")
            return "fallback response"

        monkeypatch.setattr(gw, "_call_provider", fake_call)
        assert gw.analyze("sys", "usr") == "fallback response"
        assert calls == ["deepseek", "openai"]

    def test_unknown_explicit_provider_raises(self, monkeypatch):
        for p in _REGISTERED_PROVIDERS:
            monkeypatch.delenv(p.api_key_env, raising=False)
        monkeypatch.setenv("DEEPSEEK_API_KEY", "test-ds-key")
        reset_config()

        gw = LLMGateway()
        with pytest.raises(LLMNotAvailableError):
            gw.analyze("sys", "usr", provider_name="claude")


class TestBilingualPrompts:
    def test_cn_prompt_is_actually_chinese(self):
        sys_cn, user_cn = get_analysis_prompt("cn")
        assert "金融数据分析师" in sys_cn
        assert "公司概况" in user_cn

    def test_en_prompt_is_english(self):
        sys_en, user_en = get_analysis_prompt("en")
        assert "financial data analyst" in sys_en
        assert "Company Overview" in user_en
