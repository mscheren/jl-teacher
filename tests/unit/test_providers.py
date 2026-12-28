from dataclasses import replace

import httpx2
import pytest

from jl_teacher.config import Settings
from jl_teacher.llm.client import OpenAICompatibleClient, llm_endpoint
from jl_teacher.llm.errors import LLMError
from jl_teacher.llm.models import list_models
from jl_teacher.llm.providers import MAX_IMAGE_BYTES, PROVIDERS, check_presets, provider_of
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


@pytest.mark.parametrize(
    "values",
    [
        {"placeholders": {}},
        {"placeholders": {"region": "R", "other": "O"}},
        {"base_url": "https://example.com"},
        {"max_image_bytes": MAX_IMAGE_BYTES + 1},
    ],
)
def test_inconsistent_preset_is_rejected(values):
    with pytest.raises(ValueError, match="Amazon Bedrock"):
        replace(PROVIDERS["bedrock"], **values)


def test_incomplete_presets_are_rejected():
    with pytest.raises(ValueError, match="ProviderId"):
        check_presets({name: preset for name, preset in PROVIDERS.items() if name != "azure"})
    with pytest.raises(ValueError, match="belongs to openai"):
        check_presets({**PROVIDERS, "anthropic": replace(PROVIDERS["anthropic"], base_url="https://api.openai.com")})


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


def test_time_limit_of_a_provider(monkeypatch):
    monkeypatch.setitem(PROVIDERS, "bedrock", replace(PROVIDERS["bedrock"], time_limit=7))
    assert llm_endpoint(Settings(llm_provider="bedrock")).time_limit == 7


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
