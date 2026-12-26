"""What the settings page shows: the stored values and the ones that apply without them."""

from collections.abc import Mapping
from typing import Any, Literal, TypedDict

from jl_teacher.config import Settings
from jl_teacher.llm.providers import PROVIDERS, ProviderId
from jl_teacher.secret_store import llm_key_name
from jl_teacher.settings_merge import key_name, without_ui
from jl_teacher.settings_store import LLMSettings, StoredSettings


class Fallback(TypedDict):
    """A value that applies if nothing is stored. An effort is empty if the parameter is not sent."""

    value: str
    source: Literal["env", "default"]


class ProviderState(TypedDict):
    """What the UI shows for a provider."""

    label: str
    template: str  # the address with its placeholders
    placeholders: dict[str, str]  # descriptions by name
    key_page: str
    is_key_required: bool
    lists_models: bool
    notes: tuple[str, ...]
    key_source: Literal["ui", "env"] | None
    llm: dict[str, Any]  # the stored LLMSettings
    base_url: str  # applies if none is stored, empty if there is none
    fallback: dict[str, dict[Literal["model", "effort"], Fallback]]  # by function


class SettingsState(TypedDict):
    """What the UI shows. The API keys themselves are never part of it."""

    problem: str | None  # why the stored settings are not used
    provider: ProviderId  # the one in use
    providers: dict[ProviderId, ProviderState]


def _fallback(value: str | None, default: str | None) -> Fallback:
    return {"value": value or "", "source": "default" if value == default else "env"}


def _provider_state(
    name: ProviderId, settings: Settings, stored: StoredSettings, has_key: Mapping[str, bool]
) -> ProviderState:
    provider, base = PROVIDERS[name], without_ui(settings, name)
    llm = stored.providers.get(name, LLMSettings())
    stored_key = key_name(settings, stored, name)
    key_source: Literal["ui", "env"] | None = None
    if has_key.get(stored_key):
        key_source = "ui"
    elif base.llm_api_key and stored_key == llm_key_name(base.llm_base_url):
        key_source = "env"
    return {
        "label": provider.label,
        "template": provider.base_url,
        "placeholders": provider.placeholders,
        "key_page": provider.key_page,
        "is_key_required": provider.is_key_required,
        "lists_models": provider.lists_models,
        "notes": provider.notes,
        "key_source": key_source,
        "llm": llm.model_dump(),
        "base_url": base.llm_base_url,
        "fallback": {
            function: {
                "model": _fallback(getattr(base, f"model_{function}"), provider.model),
                "effort": _fallback(
                    getattr(base, f"reasoning_effort_{function}"), getattr(Settings, f"reasoning_effort_{function}")
                ),
            }
            for function in llm.functions()
        },
    }


def settings_state(
    settings: Settings, stored: StoredSettings, has_key: Mapping[str, bool], problem: str | None = None
) -> SettingsState:
    """The state for the UI.

    Args:
        settings: The ones from .env.
        stored: The ones from the UI.
        has_key: By the name of a key whether it is stored.
        problem: Why the stored settings cannot be used.
    """
    return {
        "problem": problem,
        "provider": stored.provider or settings.llm_provider,
        "providers": {name: _provider_state(name, settings, stored, has_key) for name in PROVIDERS},
    }
