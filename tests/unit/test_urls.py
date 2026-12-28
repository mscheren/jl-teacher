import pytest

from jl_teacher.catalogue import InvalidValueError
from jl_teacher.urls import normalized_base_url
from tests.errors import raises


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (" https://example.com/v1 ", "https://example.com/v1/"),
        ("https://example.com/v1/chat/completions", "https://example.com/v1/"),
        ("https://example.com/v1/chat/completions/", "https://example.com/v1/"),
        ("https://example.com/v1/audio/transcriptions", "https://example.com/v1/"),
        ("https://example.com", "https://example.com/"),
        ("http://localhost:11434/v1/", "http://localhost:11434/v1/"),
        ("http://127.0.0.1:1234/v1", "http://127.0.0.1:1234/v1/"),
        ("http://192.168.1.7/v1", "http://192.168.1.7/v1/"),
        ("http://[::1]:8080/v1", "http://[::1]:8080/v1/"),
        ("http://nas.local/v1", "http://nas.local/v1/"),
        ("http://nas/v1", "http://nas/v1/"),
    ],
)
def test_valid_addresses(value, expected):
    assert normalized_base_url(value) == expected


@pytest.mark.parametrize(
    ("value", "key"),
    [
        ("", "address.invalid"),
        ("example.com/v1", "address.invalid"),
        ("ftp://example.com", "address.invalid"),
        ("https://", "address.invalid"),
        ("https://exam ple.com", "address.invalid"),
        ("https://example.com:port", "address.invalid"),
        ("https://[::1", "address.invalid"),
        ("https://{resource}.openai.azure.com/openai/v1/", "address.placeholder"),
        ("https://user:password@example.com", "address.extra_parts"),
        ("https://example.com/v1?key=1", "address.extra_parts"),
        ("https://example.com/v1#a", "address.extra_parts"),
        ("http://example.com/v1", "address.key_not_encrypted"),
        ("http://8.8.8.8/v1", "address.key_not_encrypted"),
        ("http://0.0.0.0/v1", "address.key_not_encrypted"),
        ("http://localhost.example.com/v1", "address.key_not_encrypted"),
    ],
)
def test_invalid_addresses(value, key):
    with raises(InvalidValueError, key):
        normalized_base_url(value)
