"""What the settings page shows: the stored values and the ones that apply without them."""

from collections.abc import Mapping
from typing import Any, Literal, TypedDict

from jl_teacher.catalogue import Text, languages
from jl_teacher.config import DEFAULT_EFFORTS, Settings
from jl_teacher.levels import DEFAULT_LEVEL, Level
from jl_teacher.llm.providers import PROVIDERS, ProviderId
from jl_teacher.secret_store import llm_key_name
from jl_teacher.settings_merge import env_key, llm_base_url, speech_base_url, speech_without_ui, without_ui
from jl_teacher.settings_store import LLMSettings, ModelFunction, SpeechServiceSettings, StoredSettings
from jl_teacher.speech.services import SPEECH_SERVICES, SpeechChoice, SpeechServiceId

KeySource = Literal["ui", "env"] | None


class Fallback(TypedDict):
    """A value that applies if nothing is stored. An effort is empty if the parameter is not sent."""

    value: str
    source: Literal["env", "default"]


class ProviderState(TypedDict):
    """What the UI shows for a provider."""

    label: str | Text
    template: str  # the address with its placeholders
    placeholders: dict[str, Text]  # descriptions by name
    key_page: str
    is_key_required: bool
    lists_models: bool
    notes: tuple[Text, ...]
    key_source: KeySource
    llm: dict[str, Any]  # the stored LLMSettings
    base_url: str  # applies if none is stored, empty if there is none
    speech: SpeechChoice  # the service that is used automatically
    fallback: dict[ModelFunction, dict[Literal["model", "effort"], Fallback]]  # by function


class SpeechServiceState(TypedDict):
    """What the UI shows for a service for speech to text."""

    label: str | Text
    note: Text
    key_page: str
    key_source: KeySource
    stored: dict[str, Any]  # the SpeechServiceSettings
    base_url: str  # applies if none is stored
    model: Fallback


class SpeechState(TypedDict):
    """What the UI shows for speech to text."""

    is_on: bool
    service: SpeechChoice | None  # the stored one, None: automatically
    services: dict[SpeechServiceId, SpeechServiceState]


class LanguageState(TypedDict):
    """The languages of the interface."""

    names: dict[str, str]  # by code
    used: str
    default: str  # used without a choice


class LevelState(TypedDict):
    """The level of the learner."""

    used: Level
    is_chosen: bool


class SettingsState(TypedDict):
    """What the UI shows. The API keys themselves are never part of it."""

    problem: Text | None  # why the stored settings are not used
    language: LanguageState
    level: LevelState
    provider: ProviderId  # the one in use
    providers: dict[ProviderId, ProviderState]
    speech: SpeechState
    learner: dict[str, str]  # the LearnerSettings
    focus: dict[str, Any]  # the FocusSettings
    reminders: dict[str, Any]  # the ReminderSettings
    has_alerts: bool


def _fallback(value: str | None, default: str | None) -> Fallback:
    return {"value": value or "", "source": "default" if value == default else "env"}


def _key_source(settings: Settings, has_key: Mapping[str, bool], base_url: str) -> KeySource:
    if has_key.get(llm_key_name(base_url)):
        return "ui"
    return "env" if env_key(settings, base_url) else None


def _provider_state(
    name: ProviderId, settings: Settings, stored: StoredSettings, has_key: Mapping[str, bool]
) -> ProviderState:
    provider, base = PROVIDERS[name], without_ui(settings, name)
    llm = stored.providers.get(name, LLMSettings())
    return {
        "label": provider.label,
        "template": provider.base_url,
        "placeholders": provider.placeholders,
        "key_page": provider.key_page,
        "is_key_required": provider.is_key_required,
        "lists_models": provider.lists_models,
        "notes": provider.notes,
        "key_source": _key_source(settings, has_key, llm_base_url(settings, stored, name)),
        "llm": llm.model_dump(),
        "base_url": base.llm_base_url,
        "speech": speech_without_ui(settings, name).speech_service,
        "fallback": {
            function: {
                "model": _fallback(options.model, provider.model),
                "effort": _fallback(options.effort, DEFAULT_EFFORTS[function]),
            }
            for function, options in base.models.items()
        },
    }


def _speech_state(
    settings: Settings, stored: StoredSettings, has_key: Mapping[str, bool], provider: ProviderId
) -> SpeechState:
    services: dict[SpeechServiceId, SpeechServiceState] = {}
    for name, service in SPEECH_SERVICES.items():
        base = speech_without_ui(settings, settings.llm_provider, name)
        services[name] = {
            "label": service.label,
            "note": service.note,
            "key_page": service.key_page,
            "key_source": _key_source(settings, has_key, speech_base_url(settings, stored, name)),
            "stored": stored.speech.services.get(name, SpeechServiceSettings()).model_dump(),
            "base_url": base.speech_base_url,
            "model": _fallback(base.model_transcription, service.model),
        }
    used = speech_without_ui(settings, provider, stored.speech.service).speech_service
    return {"is_on": used != "off", "service": stored.speech.service, "services": services}


def settings_state(
    settings: Settings, stored: StoredSettings, has_key: Mapping[str, bool], problem: Text | None = None
) -> SettingsState:
    """The state for the UI.

    Args:
        settings: The ones from .env.
        stored: The ones from the UI.
        has_key: By the name of a key whether it is stored.
        problem: Why the stored settings cannot be used.

    Returns:
        The state, which contains no keys.
    """
    provider, level = stored.provider or settings.llm_provider, stored.level or settings.level
    return {
        "problem": problem,
        "language": {
            "names": languages(),
            "used": stored.language or settings.language,
            "default": settings.language,
        },
        "level": {"used": level or DEFAULT_LEVEL, "is_chosen": level is not None},
        "provider": provider,
        "providers": {name: _provider_state(name, settings, stored, has_key) for name in PROVIDERS},
        "speech": _speech_state(settings, stored, has_key, provider),
        "learner": stored.learner.model_dump(),
        "focus": stored.focus.model_dump(),
        "reminders": stored.reminders.model_dump(),
        "has_alerts": settings.has_alerts,
    }
