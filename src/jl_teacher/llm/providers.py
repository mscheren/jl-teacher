"""Presets for providers with an OpenAI-compatible API. They are filled into the settings page and can be changed."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal, get_args

from jl_teacher.catalogue import Text
from jl_teacher.llm.capabilities import Capabilities
from jl_teacher.urls import GEMINI_HOST, host

ProviderId = Literal["gemini", "openai", "azure", "bedrock", "anthropic", "other"]

MAX_IMAGE_BYTES = 14_250_000  # about 19 MB in Base64, which leaves 1 MB of the usual limit for the texts


@dataclass(frozen=True)
class Provider:  # pylint: disable=too-many-instance-attributes  # one per property
    """A preset. The values are from the documentation of the provider."""

    label: str | Text  # a name, or a text if it is a description
    hosts: str  # regular expression for the hosts that belong to the provider
    base_url: str  # with placeholders such as {region}, empty if the user has to enter it
    model: str  # default for all functions, empty if the user has to enter it
    placeholders: dict[str, Text] = field(default_factory=dict)  # descriptions by name
    key_page: str = ""  # where the user creates a key
    key_header: str = "Authorization"
    is_key_required: bool = True
    lists_models: bool = True  # GET models works
    time_limit: float = 60.0  # seconds for a request with its retries
    capabilities: Capabilities = Capabilities()  # start values, corrected by the answers of the API
    max_image_bytes: int = 14_000_000  # images per request: most accept 20 MB and Base64 adds a third
    notes: tuple[Text, ...] = ()

    def __post_init__(self) -> None:
        """Raise a ValueError if the values do not fit together."""
        if set(re.findall(r"{(\w+)}", self.base_url)) != self.placeholders.keys():
            raise ValueError(f"{self.label}: every placeholder of the address needs a description")
        if self.max_image_bytes > MAX_IMAGE_BYTES:
            raise ValueError(f"{self.label}: max_image_bytes exceeds the limit of the APIs")

    def headers(self, key: str) -> dict[str, str] | None:
        """The headers with the key.

        Args:
            key: The API key, empty if there is none.

        Returns:
            The headers, None if a required key is missing.
        """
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
        notes=(Text("provider.gemini_note"),),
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
        placeholders={"resource": Text("provider.azure_resource")},
        model="",
        key_page="https://ai.azure.com",
        key_header="api-key",
        notes=(Text("provider.azure_note"),),
    ),
    "bedrock": Provider(
        label="Amazon Bedrock",
        hosts=r"bedrock-runtime\..+\.amazonaws\.com|bedrock-mantle\..+\.api\.aws",
        base_url="https://bedrock-runtime.{region}.amazonaws.com/openai/v1/",
        placeholders={"region": Text("provider.bedrock_region")},
        model="global.openai.gpt-6.1-terra",
        key_page="https://console.aws.amazon.com/bedrock",
        lists_models=False,  # only the endpoint bedrock-mantle
        time_limit=150.0,  # the first request with a new response schema can take 90 s
        max_image_bytes=2_500_000,  # Gemma accepts 3.5 MB per request
        notes=(
            Text("provider.bedrock_models"),
            Text("provider.bedrock_key"),
            Text("provider.bedrock_global"),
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
            Text("provider.anthropic_tests"),
            Text("provider.anthropic_effort"),
        ),
    ),
    "other": Provider(
        label=Text("provider.other"),
        hosts=".*",
        base_url="",
        model="",
        is_key_required=False,
        notes=(Text("provider.other_note"),),
    ),
}

SETUP_PROVIDER: ProviderId = "gemini"  # of the guided setup, see setup-page.js


def check_presets(providers: Mapping[ProviderId, Provider]) -> None:
    """Check that every provider has a preset and that its address belongs to it.

    Args:
        providers: The presets by id.

    Raises:
        ValueError: If a preset is missing or its address belongs to another provider.
    """
    if tuple(providers) != get_args(ProviderId):
        raise ValueError("The presets are not the ones of ProviderId")
    for name, provider in providers.items():
        address = host(re.sub(r"{\w+}", "x", provider.base_url))
        first = next((key for key, other in providers.items() if re.fullmatch(other.hosts, address)), None)
        if provider.base_url and first != name:
            raise ValueError(f"{provider.label}: the address belongs to {first}")


check_presets(PROVIDERS)


def provider_of(base_url: str) -> ProviderId:
    """The provider an address belongs to.

    Args:
        base_url: The address of an API.

    Returns:
        The id of the provider, `other` for an unknown host.
    """
    name = host(base_url)
    return next(key for key, provider in PROVIDERS.items() if re.fullmatch(provider.hosts, name))


def provider_label(base_url: str) -> str:
    """The name of the provider for messages.

    Args:
        base_url: The address of an API.

    Returns:
        The name of the preset, the host if there is none.
    """
    provider = provider_of(base_url)
    return host(base_url) if provider == "other" else str(PROVIDERS[provider].label)
