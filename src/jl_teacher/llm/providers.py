"""Presets for providers with an OpenAI-compatible API. They are filled into the settings page and can be changed."""

import re
from dataclasses import dataclass, field
from typing import Literal

from jl_teacher.llm.capabilities import Capabilities
from jl_teacher.urls import GEMINI_HOST, host

ProviderId = Literal["gemini", "openai", "azure", "bedrock", "anthropic", "other"]


@dataclass(frozen=True)
class Provider:  # pylint: disable=too-many-instance-attributes  # one per property
    """A preset. The values are from the documentation of the provider."""

    label: str
    hosts: str  # regular expression for the hosts that belong to the provider
    base_url: str  # with placeholders such as {region}, empty if the user has to enter it
    model: str  # default for all functions, empty if the user has to enter it
    placeholders: dict[str, str] = field(default_factory=dict)  # descriptions by name
    key_page: str = ""  # where the user creates a key
    key_header: str = "Authorization"
    is_key_required: bool = True
    lists_models: bool = True  # GET models works
    time_limit: float = 60.0  # seconds for a request with its retries
    capabilities: Capabilities = Capabilities()  # start values, corrected by the answers of the API
    max_image_bytes: int = 14_000_000  # images per request: most accept 20 MB and Base64 adds a third
    notes: tuple[str, ...] = ()

    def headers(self, key: str) -> dict[str, str] | None:
        """The headers with the key, None if a required key is missing."""
        if not key:
            return None if self.is_key_required else {}
        return {self.key_header: f"Bearer {key}" if self.key_header == "Authorization" else key}

    @property
    def default_url(self) -> str:
        """The address, empty if the user has to complete it."""
        return "" if self.placeholders else self.base_url


PROVIDERS: dict[ProviderId, Provider] = {
    "gemini": Provider(
        label="Google Gemini",
        hosts=re.escape(GEMINI_HOST),
        base_url=f"https://{GEMINI_HOST}/v1beta/openai/",
        model="gemini-3.5-flash-lite",
        key_page="https://aistudio.google.com/apikey",
        notes=("Free quota available. Google may use the content of free requests to improve its products.",),
    ),
    "openai": Provider(
        label="OpenAI",
        hosts=r"([a-z]+\.)?api\.openai\.com",
        base_url="https://api.openai.com/v1/",
        model="gpt-6.1-terra",
        key_page="https://platform.openai.com/api-keys",
    ),
    "azure": Provider(
        label="Azure / Microsoft Foundry",
        hosts=r".+\.(openai|services\.ai|cognitiveservices)\.azure\.com",
        base_url="https://{resource}.openai.azure.com/openai/v1/",
        placeholders={"resource": "Name of the Azure resource"},
        model="",
        key_page="https://ai.azure.com",
        key_header="api-key",
        notes=("The model is the name of your deployment.",),
    ),
    "bedrock": Provider(
        label="Amazon Bedrock",
        hosts=r"bedrock-runtime\..+\.amazonaws\.com|bedrock-mantle\..+\.api\.aws",
        base_url="https://bedrock-runtime.{region}.amazonaws.com/openai/v1/",
        placeholders={"region": "AWS region, for example eu-central-1"},
        model="global.openai.gpt-6.1-terra",
        key_page="https://console.aws.amazon.com/bedrock",
        lists_models=False,  # only the endpoint bedrock-mantle
        time_limit=150.0,  # the first request with a new response schema can take 90 s
        max_image_bytes=2_500_000,  # Gemma accepts 3.5 MB per request
        notes=(
            "Only models with the API Chat Completions work, for example not the Claude and Nova models.",
            "Use a long-term key. Short-term keys end after 12 hours at the latest.",
            "Models whose id starts with global. can be processed in every AWS region.",
        ),
    ),
    "anthropic": Provider(
        label="Claude API",
        hosts=r"api\.anthropic\.com",
        base_url="https://api.anthropic.com/v1/",
        model="claude-sonnet-5-6",
        key_page="https://platform.claude.com/keys/api-keys",
        lists_models=False,
        capabilities=Capabilities(formats=("json_schema", "prompt"), temperature=False),
        notes=(
            "Anthropic intends this interface for tests and comparisons.",
            "The reasoning effort is ignored.",
        ),
    ),
    "other": Provider(
        label="Other (OpenAI-compatible)",
        hosts=".*",
        base_url="",
        model="",
        is_key_required=False,
        notes=("For example OpenRouter, Mistral, Groq, Ollama or LM Studio. Local servers often need no key.",),
    ),
}


def provider_of(base_url: str) -> ProviderId:
    """The provider an address belongs to."""
    name = host(base_url)
    return next(key for key, provider in PROVIDERS.items() if re.fullmatch(provider.hosts, name))


def provider_label(base_url: str) -> str:
    """The name of the provider for messages, the host if it is not one of the presets."""
    provider = provider_of(base_url)
    return host(base_url) if provider == "other" else PROVIDERS[provider].label
