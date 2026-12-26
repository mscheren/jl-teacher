import pytest

from jl_teacher.urls import normalized_base_url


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
    ("value", "message"),
    [
        ("", "starts with https"),
        ("example.com/v1", "starts with https"),
        ("ftp://example.com", "starts with https"),
        ("https://", "starts with https"),
        ("https://exam ple.com", "starts with https"),
        ("https://example.com:port", "starts with https"),
        ("https://[::1", "starts with https"),
        ("https://{resource}.openai.azure.com/openai/v1/", "in braces"),
        ("https://user:password@example.com", "user name"),
        ("https://example.com/v1?key=1", "user name"),
        ("https://example.com/v1#a", "user name"),
        ("http://example.com/v1", "local network"),
        ("http://8.8.8.8/v1", "local network"),
        ("http://0.0.0.0/v1", "local network"),
        ("http://localhost.example.com/v1", "local network"),
    ],
)
def test_invalid_addresses(value, message):
    with pytest.raises(ValueError, match=message):
        normalized_base_url(value)
