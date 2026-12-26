import base64
from typing import get_args

import httpx2
import pytest

from jl_teacher.config import Settings
from jl_teacher.llm.client import OpenAICompatibleClient, llm_endpoint
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.models import list_models
from jl_teacher.llm.providers import PROVIDERS, ProviderId, provider_of
from jl_teacher.llm.schemas.kanji import SessionTitle
from jl_teacher.llm.transport import Endpoint


def _answer(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(200, json={"choices": [{"message": {"content": '{"title": "T"}'}}]})


@pytest.mark.parametrize(
    ("provider", "base_url", "header"),
    [
        ("gemini", "https://generativelanguage.googleapis.com/v1beta/openai/", ("authorization", "Bearer key")),
        ("openai", "https://api.openai.com/v1/", ("authorization", "Bearer key")),
        ("azure", "https://example.openai.azure.com/openai/v1/", ("api-key", "key")),
        ("bedrock", "https://bedrock-runtime.eu-central-1.amazonaws.com/openai/v1/", ("authorization", "Bearer key")),
        ("anthropic", "https://api.anthropic.com/v1/", ("authorization", "Bearer key")),
        ("other", "http://localhost:11434/v1/", ("authorization", "Bearer key")),
    ],
)
def test_address_and_key_of_a_request(provider, base_url, header):
    requests = []

    def handle(request):
        requests.append(request)
        return _answer(request)

    settings = Settings(llm_api_key="key", llm_provider=provider, llm_base_url=base_url)
    client = OpenAICompatibleClient(llm_endpoint(settings), httpx2.MockTransport(handle))
    assert client.parse("m", [], SessionTitle, None).title == "T"
    assert str(requests[0].url) == f"{base_url}chat/completions"
    assert requests[0].headers[header[0]] == header[1]
    assert ("authorization" in requests[0].headers) == (header[0] == "authorization")
    assert provider_of(base_url) == provider


def test_all_providers_have_a_preset():
    assert tuple(PROVIDERS) == get_args(ProviderId)
    for name, provider in PROVIDERS.items():
        url = provider.base_url
        for placeholder in provider.placeholders:
            assert f"{{{placeholder}}}" in url
            url = url.replace(f"{{{placeholder}}}", "x")
        assert "{" not in url
        assert not url or provider_of(url) == name
        assert len(base64.b64encode(bytes(provider.max_image_bytes))) < 19_000_000  # leaves 1 MB for the texts


@pytest.mark.parametrize(
    ("url", "provider"),
    [
        ("https://eu.api.openai.com/v1/", "openai"),
        ("https://x.services.ai.azure.com/openai/v1/", "azure"),
        ("https://bedrock-mantle.us-east-1.api.aws/v1/", "bedrock"),
        ("https://api.openai.com.example.com/v1/", "other"),
        ("https://example.com/api.anthropic.com/", "other"),
        ("", "other"),
    ],
)
def test_provider_of_an_address(url, provider):
    assert provider_of(url) == provider


def test_key_is_optional_only_for_other_providers():
    local = llm_endpoint(Settings(llm_provider="other", llm_base_url="http://localhost:11434/v1/"))
    assert (local.label, local.headers) == ("localhost:11434", {})
    assert llm_endpoint(Settings(llm_provider="openai")).headers is None


def test_time_limit_of_a_provider():
    assert llm_endpoint(Settings(llm_provider="bedrock")).time_limit == 150
    assert llm_endpoint(Settings()).time_limit == 60


def _models(response) -> list[str]:
    def handle(request):
        assert (request.method, request.url.path, request.content) == ("GET", "/v1/models", b"")
        return response

    return list_models(Endpoint("Example", "https://example.com/v1/", {}), httpx2.MockTransport(handle))


def test_list_of_models():
    data = [{"id": "models/b", "owned_by": "x"}, {"id": "a"}, {"id": "b"}]
    assert _models(httpx2.Response(200, json={"object": "list", "data": data})) == ["a", "b"]


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx2.Response(200, text="<html>"), "returned no usable list"),
        (httpx2.Response(200, json={"models": []}), "returned no usable list"),
        (httpx2.Response(404), "does not offer this function"),
        (httpx2.Response(401), "API key is not valid"),
    ],
)
def test_failed_list_of_models(response, message):
    with pytest.raises(LLMError, match=message):
        _models(response)
