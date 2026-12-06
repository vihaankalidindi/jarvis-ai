import json

import httpx
import pytest

from scripts.benchmark_local import loopback_url, measure


def test_benchmark_only_calls_local_installed_model():
    seen = []

    def respond(request):
        seen.append((request.method, request.url.path))
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]})
        assert json.loads(request.content)["options"]["num_ctx"] == 4096
        return httpx.Response(200, json={"eval_count": 40, "eval_duration": 2_000_000_000})

    with httpx.Client(
        base_url="http://127.0.0.1:11434", transport=httpx.MockTransport(respond)
    ) as client:
        result = measure("http://127.0.0.1:11434", "qwen3:8b", client)
    assert result["tokens_per_second"] == 20
    assert seen == [("GET", "/api/tags"), ("POST", "/api/generate")]


@pytest.mark.parametrize(
    "url",
    [
        "https://127.0.0.1:11434",
        "http://example.com",
        "http://100.90.0.1:11434",
        "http://user@localhost:11434",
    ],
)
def test_benchmark_rejects_non_loopback(url):
    with pytest.raises(ValueError):
        loopback_url(url)
