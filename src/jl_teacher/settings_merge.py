"""Combines the settings from .env with the ones from the UI."""

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from jl_teacher.config import ModelOptions, Settings, default_models
from jl_teacher.llm.providers import PROVIDERS, ProviderId
from jl_teacher.secret_store import SecretStore, llm_key_name
from jl_teacher.settings_store import (
    FunctionSettings,
    LLMSettings,
    ModelFunction,
    SpeechServiceSettings,
    StoredSettings,
)
from jl_teacher.speech.services import SPEECH_SERVICES, SpeechChoice, SpeechServiceId, default_choice
from jl_teacher.urls import host


def without_ui(settings: Settings, provider: ProviderId) -> Settings:
    """What applies for a provider without values from the UI.

    Args:
        settings: The ones from .env.
        provider: The provider of the language model.

    Returns:
        The values from .env, if they are for this provider, otherwise its preset.
    """
    if provider == settings.llm_provider:
        return settings
    preset = PROVIDERS[provider]
    return replace(
        settings,
        llm_provider=provider,
        llm_base_url=preset.default_url,
        llm_api_key="",
        models=default_models(preset.model),
    )


def speech_without_ui(settings: Settings, provider: ProviderId, choice: SpeechChoice | None = None) -> Settings:
    """What applies for speech to text without values from the UI, except for the choice of the service.

    Args:
        settings: The ones from .env.
        provider: The provider of the language model. Another one than in .env gets the service that fits it.
        choice: The service. None: automatically.

    Returns:
        The settings with the address, key and model of the service.
    """
    automatic = settings.speech_service if provider == settings.llm_provider else default_choice(provider)
    service = choice or automatic
    if service == settings.speech_service:
        return settings
    if service == "off":
        return replace(settings, speech_service="off", speech_api_key="")
    preset = SPEECH_SERVICES[service]
    return replace(
        settings,
        speech_service=service,
        speech_base_url=preset.base_url,
        speech_api_key=env_key(settings, preset.base_url),
        model_transcription=preset.model,
    )


def env_key(settings: Settings, base_url: str) -> str:
    """The key from .env for an address.

    Args:
        settings: The ones from .env.
        base_url: The address. Only its host counts.

    Returns:
        The key, empty if there is none for the host.
    """
    if host(base_url) == host(settings.llm_base_url) and settings.llm_api_key:
        return settings.llm_api_key
    return settings.speech_api_key if host(base_url) == host(settings.speech_base_url) else ""


def llm_base_url(settings: Settings, stored: StoredSettings, provider: ProviderId) -> str:
    """The address of a provider.

    Args:
        settings: The ones from .env.
        stored: The ones from the UI.
        provider: The provider of the language model.

    Returns:
        The address, empty if it is not set.
    """
    llm = stored.providers.get(provider, LLMSettings())
    return llm.base_url or without_ui(settings, provider).llm_base_url


def speech_base_url(settings: Settings, stored: StoredSettings, service: SpeechServiceId) -> str:
    """The address of a service for speech to text.

    Args:
        settings: The ones from .env.
        stored: The ones from the UI.
        service: The service for speech to text.

    Returns:
        The address from the UI, otherwise the one from .env or the preset.
    """
    values = stored.speech.services.get(service, SpeechServiceSettings())
    return values.base_url or speech_without_ui(settings, settings.llm_provider, service).speech_base_url


def key_names(settings: Settings, stored: StoredSettings) -> set[str]:
    """The names of all keys that the settings can use, stored or not.

    Args:
        settings: The ones from .env.
        stored: The ones from the UI.

    Returns:
        The names for the secret store.
    """
    urls = [
        *(llm_base_url(settings, stored, provider) for provider in PROVIDERS),
        *(speech_base_url(settings, stored, service) for service in SPEECH_SERVICES),
    ]
    return {llm_key_name(url) for url in urls}


def _merge_speech(settings: Settings, stored: StoredSettings, secrets: SecretStore, provider: ProviderId) -> Settings:
    base = speech_without_ui(settings, provider, stored.speech.service)
    if base.speech_service == "off":
        return base
    values = stored.speech.services.get(base.speech_service, SpeechServiceSettings())
    base_url = values.base_url or base.speech_base_url
    return replace(
        base,
        speech_base_url=base_url,
        speech_api_key=secrets.get(llm_key_name(base_url)) or env_key(settings, base_url),
        model_transcription=values.model or base.model_transcription,
    )


def _merge_options(function: FunctionSettings, fallback: ModelOptions) -> ModelOptions:
    effort = fallback.effort if function.effort is None else function.effort or None
    return ModelOptions(function.model or fallback.model, effort)


def _merge_models(models: Mapping[ModelFunction, ModelOptions], llm: LLMSettings) -> dict[ModelFunction, ModelOptions]:
    """The options with the values from the UI. The learning focus uses the ones of the chat if it has none."""
    result: dict[ModelFunction, ModelOptions] = {
        name: _merge_options(function, ModelOptions(llm.model or models[name].model, models[name].effort))
        for name, function in llm.functions().items()
        if name != "focus"
    }
    return {**result, "focus": _merge_options(llm.focus, result["chat"])}


def merge_stored(settings: Settings, stored: StoredSettings, secrets: SecretStore) -> Settings:
    """Replace the values that are set in the UI. The others keep the value from .env or the default.

    Args:
        settings: The ones from .env.
        stored: The ones from the UI.
        secrets: Contains the keys from the UI.

    Returns:
        The settings that apply.

    Raises:
        StoreError: If the secrets cannot be read.
    """
    provider = stored.provider or settings.llm_provider
    speech = _merge_speech(settings, stored, secrets, provider)
    base = without_ui(settings, provider)
    llm = stored.providers.get(provider, LLMSettings())
    base_url = llm.base_url or base.llm_base_url
    changes: dict[str, Any] = {
        "language": stored.language or settings.language,
        "level": stored.level or settings.level,
        "llm_base_url": base_url,
        "llm_api_key": secrets.get(llm_key_name(base_url)) or env_key(settings, base_url),
        "speech_service": speech.speech_service,
        "speech_base_url": speech.speech_base_url,
        "speech_api_key": speech.speech_api_key,
        "model_transcription": speech.model_transcription,
        "learner": stored.learner,
        "focus": stored.focus,
        "reminders": stored.reminders,
        "storage": stored.storage,
    }
    return replace(base, models=_merge_models(base.models, llm), **changes)
