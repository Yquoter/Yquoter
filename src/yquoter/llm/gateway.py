# yquoter/llm/gateway.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Unified multi-provider LLM gateway with automatic detection and fallback."""

from dataclasses import dataclass
import re
from typing import Any, Dict, List, Optional

from yquoter.core.config import get_env_setting
from yquoter.core.logger import get_logger

logger = get_logger(__name__)

_PROVIDER_ALIASES: Dict[str, str] = {
    "deepseek": "deepseek",
    "openai": "openai",
    "chatgpt": "openai",
    "gpt": "openai",
    "gpt4": "openai",
    "gpt4o": "openai",
    "qwen": "qwen",
    "tongyi": "qwen",
    "kimi": "kimi",
    "moonshot": "kimi",
    "claude": "claude",
    "anthropic": "claude",
    "gemini": "gemini",
    "google": "gemini",
    "googlegemini": "gemini",
}


def normalize_provider_name(name: Optional[str]) -> Optional[str]:
    """Normalize a user-supplied LLM provider alias to its canonical name."""
    if not name:
        return None
    cleaned = re.sub(r"[\s\-_]", "", name.strip().lower())
    return _PROVIDER_ALIASES.get(cleaned)


@dataclass
class LLMProvider:
    """Configuration metadata for a single LLM provider."""

    name: str
    api_key_env: str
    api_base_env: str
    default_api_base: str
    default_model: str
    priority: int
    model_env: Optional[str] = None
    api_type: str = "openai_compat"
    chat_endpoint: str = "/v1/chat/completions"


_REGISTERED_PROVIDERS: List[LLMProvider] = [
    LLMProvider(
        name="deepseek",
        api_key_env="DEEPSEEK_API_KEY",
        api_base_env="DEEPSEEK_API_BASE",
        default_api_base="https://api.deepseek.com",
        default_model="deepseek-chat",
        model_env="DEEPSEEK_MODEL",
        priority=10,
    ),
    LLMProvider(
        name="openai",
        api_key_env="OPENAI_API_KEY",
        api_base_env="OPENAI_API_BASE",
        default_api_base="https://api.openai.com",
        default_model="gpt-4.1-mini",
        model_env="OPENAI_MODEL",
        priority=20,
    ),
    LLMProvider(
        name="qwen",
        api_key_env="QWEN_API_KEY",
        api_base_env="QWEN_API_BASE",
        default_api_base="https://dashscope.aliyuncs.com/compatible-mode/v1",
        default_model="qwen-plus",
        model_env="QWEN_MODEL",
        priority=30,
    ),
    LLMProvider(
        name="kimi",
        api_key_env="KIMI_API_KEY",
        api_base_env="KIMI_API_BASE",
        default_api_base="https://api.moonshot.cn",
        default_model="moonshot-v1-8k",
        model_env="KIMI_MODEL",
        priority=40,
    ),
    LLMProvider(
        name="claude",
        api_key_env="CLAUDE_API_KEY",
        api_base_env="CLAUDE_API_BASE",
        default_api_base="https://api.anthropic.com",
        default_model="claude-haiku-4-5",
        model_env="CLAUDE_MODEL",
        priority=50,
        api_type="anthropic",
        chat_endpoint="/v1/messages",
    ),
    LLMProvider(
        name="gemini",
        api_key_env="GEMINI_API_KEY",
        api_base_env="GEMINI_API_BASE",
        default_api_base="https://generativelanguage.googleapis.com/v1beta",
        default_model="gemini-2.5-flash",
        model_env="GEMINI_MODEL",
        priority=60,
        api_type="gemini",
        chat_endpoint="",
    ),
]


def _detect_active_providers() -> List[LLMProvider]:
    """Return configured providers sorted by ascending priority."""
    active = []
    for provider in _REGISTERED_PROVIDERS:
        api_key = get_env_setting(provider.api_key_env)
        if api_key and api_key.strip():
            active.append(provider)
    active.sort(key=lambda p: p.priority)
    return active


class LLMError(Exception):
    """Base exception for LLM gateway errors."""


class LLMNotAvailableError(LLMError):
    """Raised when the requested LLM provider is not configured."""


class LLMResponseError(LLMError):
    """Raised when an LLM API call fails or returns an invalid payload."""


def _build_chat_url(api_base: str, endpoint: str) -> str:
    """Join ``api_base`` and ``endpoint`` without duplicating shared path prefixes."""
    base = api_base.rstrip("/")
    ep = endpoint.lstrip("/")
    base_last = base.split("/")[-1] if "/" in base else ""
    ep_first = ep.split("/")[0] if "/" in ep else ep
    if base_last and base_last == ep_first:
        remainder = ep[len(ep_first):].lstrip("/")
        return f"{base}/{remainder}" if remainder else base
    return f"{base}/{ep}"


class LLMGateway:
    """Multi-provider LLM invocation entry point with priority-based fallback."""

    def __init__(self) -> None:
        self._active_providers = _detect_active_providers()
        self._http_client = None

    def is_available(self) -> bool:
        """Return True if at least one LLM provider has an API key configured."""
        return len(self._active_providers) > 0

    def analyze(
        self,
        system_prompt: str,
        user_prompt: str,
        provider_name: Optional[str] = None,
        temperature: float = 0.3,
        max_tokens: int = 2048,
        timeout: int = 60,
    ) -> Optional[str]:
        """Invoke an LLM provider (or cascade through active providers)."""
        if not self.is_available():
            logger.warning("No LLM provider configured.")
            return None

        if provider_name:
            normalized = normalize_provider_name(provider_name)
            provider = self._find(normalized)
            if provider is None:
                raise LLMNotAvailableError(
                    f"Provider '{provider_name}' (normalized: '{normalized}') "
                    f"is not configured. Available: {[p.name for p in self._active_providers]}"
                )
            return self._call_provider(
                provider=provider,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
            )

        last_error: Optional[Exception] = None
        for provider in self._active_providers:
            try:
                result = self._call_provider(
                    provider=provider,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout=timeout,
                )
                if result:
                    return result
            except Exception as exc:
                logger.warning("Provider %s failed: %s", provider.name, exc)
                last_error = exc

        logger.error("All LLM providers failed. Last error: %s", last_error)
        return None

    def list_providers(self) -> List[Dict[str, Any]]:
        """List active providers along with resolved model names and priorities."""
        return [
            {
                "name": p.name,
                "model": (
                    get_env_setting(p.model_env, p.default_model)
                    if p.model_env
                    else p.default_model
                ),
                "priority": p.priority,
            }
            for p in self._active_providers
        ]

    def _find(self, name: Optional[str]) -> Optional[LLMProvider]:
        if not name:
            return None
        for p in self._active_providers:
            if p.name == name:
                return p
        return None

    def _get_http_client(self):
        if self._http_client is None:
            import httpx
            self._http_client = httpx.Client(timeout=60.0)
        return self._http_client

    def _call_provider(
        self,
        provider: LLMProvider,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_tokens: int,
        timeout: int,
    ) -> Optional[str]:
        api_key = get_env_setting(provider.api_key_env, "") or ""
        api_base = get_env_setting(provider.api_base_env, provider.default_api_base) or provider.default_api_base
        model = (
            get_env_setting(provider.model_env, provider.default_model)
            if provider.model_env
            else provider.default_model
        ) or provider.default_model

        if provider.api_type == "anthropic":
            return self._call_anthropic(
                api_key, api_base, provider.chat_endpoint, model,
                system_prompt, user_prompt, temperature, max_tokens, timeout,
            )
        if provider.api_type == "gemini":
            return self._call_gemini(
                api_key, api_base, model,
                system_prompt, user_prompt, temperature, max_tokens, timeout,
            )
        return self._call_openai_compat(
            api_key, api_base, provider.chat_endpoint, model,
            system_prompt, user_prompt, temperature, max_tokens, timeout,
        )

    def _call_openai_compat(
        self, api_key: str, api_base: str, endpoint: str, model: str,
        system_prompt: str, user_prompt: str, temperature: float, max_tokens: int, timeout: int,
    ) -> Optional[str]:
        client = self._get_http_client()
        url = _build_chat_url(api_base, endpoint)
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        try:
            resp = client.post(url, json=payload, headers=headers, timeout=timeout)
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            return content.strip() if content else None
        except Exception as exc:
            raise LLMResponseError(str(exc)) from exc

    def _call_anthropic(
        self, api_key: str, api_base: str, endpoint: str, model: str,
        system_prompt: str, user_prompt: str, temperature: float, max_tokens: int, timeout: int,
    ) -> Optional[str]:
        client = self._get_http_client()
        url = _build_chat_url(api_base, endpoint)
        payload = {
            "model": model,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        try:
            resp = client.post(url, json=payload, headers=headers, timeout=timeout)
            resp.raise_for_status()
            content = resp.json()["content"][0]["text"]
            return content.strip() if content else None
        except Exception as exc:
            raise LLMResponseError(str(exc)) from exc

    def _call_gemini(
        self, api_key: str, api_base: str, model: str,
        system_prompt: str, user_prompt: str, temperature: float, max_tokens: int, timeout: int,
    ) -> Optional[str]:
        client = self._get_http_client()
        url = f"{api_base.rstrip('/')}/models/{model}:generateContent?key={api_key}"
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        try:
            resp = client.post(url, json=payload, headers={"Content-Type": "application/json"}, timeout=timeout)
            resp.raise_for_status()
            data = resp.json()
            content = (
                data.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
            )
            return content.strip() if content else None
        except Exception as exc:
            raise LLMResponseError(str(exc)) from exc

    def __repr__(self) -> str:
        providers = ", ".join(p.name for p in self._active_providers) or "none"
        return f"LLMGateway(active=[{providers}])"


def get_llm_gateway() -> LLMGateway:
    """Create and return a fresh :class:`LLMGateway` instance."""
    return LLMGateway()
