"""Client edge cases with a fake opener. No network."""

import io
import json

import pytest

from driftsmith.client import ApiError, Client


class Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): pass


def test_pagination_follows_path_when_next_link_has_another_scheme():
    seen = []

    def opener(req, timeout):
        seen.append(req.full_url)
        if "page=2" in req.full_url:
            return Resp(json.dumps({"results": [2], "next": None}).encode())
        return Resp(json.dumps({"results": [1], "next": "http://flags.example/api/api/v1/x/?page=2"}).encode())

    c = Client("https://flags.example/api", "k", opener=opener)
    assert c.get_all("/api/v1/x/") == [1, 2]
    assert seen[1] == "https://flags.example/api/api/v1/x/?page=2"


def test_response_timeout_becomes_api_error_without_the_key():
    def opener(req, timeout):
        raise TimeoutError("timed out")

    with pytest.raises(ApiError, match="no complete response") as e:
        Client("http://x", "secret-key", opener=opener).get("/y/")
    assert "secret-key" not in str(e.value)


def test_requests_carry_a_driftsmith_user_agent():
    seen = {}

    def opener(req, timeout):
        seen["ua"] = req.get_header("User-agent")
        return Resp(b"[]")

    Client("http://x", "k", opener=opener).get("/y/")
    assert seen["ua"].startswith("driftsmith/")
