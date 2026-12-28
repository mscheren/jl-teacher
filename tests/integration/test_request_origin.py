"""Which websites and host names may use the app."""

import pytest

from jl_teacher.catalogue import Text


@pytest.mark.parametrize(
    "origin", ["https://example.com", "http://localhost:3000", "http://localhost.example.com", "null", ""]
)
def test_requests_of_other_websites_are_rejected(client, origin):
    response = client.post("/api/sessions", json={"kind": "kanji"}, headers={"Origin": origin})
    assert response.status_code == 403
    assert response.get_json() == {"error": str(Text("error.other_website"))}


@pytest.mark.parametrize("host", ["localhost:5001", "127.0.0.1:5001"])
def test_requests_of_the_app_are_accepted(client, host):
    headers = {"Host": host, "Origin": f"http://{host}"}
    assert client.get("/api/sessions?kind=kanji", headers=headers).status_code == 200
    assert client.get("/api/sessions?kind=kanji", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("path", ["/", "/api/sessions?kind=kanji", "/static/js/dom.js"])
@pytest.mark.parametrize("host", ["example.com", "localhost.example.com", "192.168.1.5:5001"])
def test_other_host_names_are_rejected(client, path, host):
    assert client.get(path, headers={"Host": host}).status_code == 400
    assert client.get(path, headers={"Host": host, "Origin": f"http://{host}"}).status_code == 400
