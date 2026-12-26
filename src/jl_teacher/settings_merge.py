"""Combines the settings from .env with the ones from the UI."""

from dataclasses import replace
from typing import Any

from jl_teacher.config import Settings
from jl_teacher.llm.providers import PROVIDERS, ProviderId
from jl_teacher.secret_store import SecretStore, llm_key_name
from jl_teacher.settings_store import LLMSettings, StoredSettings
from jl_teacher.urls import host


def without_ui(settings: Settings, provider: ProviderId) -> Settings:
    """What applies for a provider without values from the UI: the ones from .env, if they are for it, or its preset."""
    if provider == settings.llm_provider:
        return settings
    preset = PROVIDERS[provider]
    values: dict[str, Any] = {}
    for name in LLMSettings().functions():
        values[f"model_{name}"] = preset.model
        values[f"reasoning_effort_{name}"] = getattr(Settings, f"reasoning_effort_{name}")
    return replace(settings, llm_provider=provider, llm_base_url=preset.default_url, llm_api_key="", **values)


def key_name(settings: Settings, stored: StoredSettings, provider: ProviderId) -> str:
    """The name of the stored key for a provider."""
    llm = stored.providers.get(provider, LLMSettings())
    return llm_key_name(llm.base_url or without_ui(settings, provider).llm_base_url)


def key_names(settings: Settings, stored: StoredSettings) -> set[str]:
    """The names of all stored keys that can be used."""
    speech = llm_key_name(settings.gemini_native_base_url)
    return {speech, *(key_name(settings, stored, provider) for provider in PROVIDERS)}


def merge_stored(settings: Settings, stored: StoredSettings, secrets: SecretStore) -> Settings:
    """Replace the values that are set in the UI. The others keep the value from .env or the default.

    Raises:
        StoreError: If the secrets cannot be read.
    """
    provider = stored.provider or settings.llm_provider
    base = without_ui(settings, provider)
    llm = stored.providers.get(provider, LLMSettings())
    base_url = llm.base_url or base.llm_base_url
    env_key = base.llm_api_key if host(base_url) == host(base.llm_base_url) else ""
    changes: dict[str, Any] = {
        "llm_base_url": base_url,
        "llm_api_key": secrets.get(llm_key_name(base_url)) or env_key,
        "speech_api_key": secrets.get(llm_key_name(settings.gemini_native_base_url)) or settings.speech_api_key,
    }
    for name, function in llm.functions().items():
        if model := function.model or llm.model:
            changes[f"model_{name}"] = model
        if function.effort is not None:
            changes[f"reasoning_effort_{name}"] = function.effort or None
    return replace(base, **changes)
