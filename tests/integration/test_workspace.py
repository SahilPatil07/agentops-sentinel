import base64
import hashlib
import os
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from agentic_worker.config import Settings
from agentic_worker.main import create_app


@pytest.mark.parametrize(
    "backend", ["sqlite", "postgres"] if os.getenv("CI_POSTGRES") else ["sqlite"]
)
def test_workspace_isolation(monkeypatch: pytest.MonkeyPatch, backend: str) -> None:
    origin = "https://testserver"
    settings = Settings(
        _env_file=None,
        hf_client_id="test",
        workspace_origin=origin,
        postgres_url=SecretStr(os.environ["CI_POSTGRES"]) if backend == "postgres" else None,
    )
    subject = "alice"
    challenge = ""

    async def send(
        self: httpx.AsyncClient, request: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        if request.url.path == "/oauth/token":
            form = parse_qs(request.content.decode())
            digest = hashlib.sha256(form["code_verifier"][0].encode()).digest()
            assert base64.urlsafe_b64encode(digest).decode().rstrip("=") == challenge
            assert form["redirect_uri"] == [origin + "/auth/callback"]
            return httpx.Response(200, json={"access_token": "fake"}, request=request)
        assert request.url.path == "/oauth/userinfo"
        return httpx.Response(
            200, json={"sub": subject, "preferred_username": subject}, request=request
        )

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    with TestClient(create_app(settings), base_url=origin, follow_redirects=False) as client:

        def login() -> None:
            nonlocal challenge
            url = client.get("/auth/login").headers["location"]
            params = parse_qs(urlsplit(url).query)
            assert params["code_challenge_method"] == ["S256"]
            challenge = params["code_challenge"][0]
            state = params["state"][0]
            path = f"/auth/callback?state={state}&code=test"
            assert client.get(path).status_code == 303
            assert client.get(path).status_code == 400
            assert client.get("/auth/me").json() == {"username": subject}

        assert client.get("/api/v1/history").status_code == 401
        client.get("/auth/login")
        assert client.get("/auth/callback?state=wrong&code=test").status_code == 400
        assert client.get("/auth/me").status_code == 401
        login()
        assert client.post("/auth/logout").status_code == 403
        client.headers["origin"] = origin
        data = dict(title="Demo", description="Extraction fails", service="demo", severity="high")
        incident = client.post("/api/v1/incidents", json=data).json()
        path = "/api/v1/incidents/" + incident["incident_id"]
        run = client.post(path + "/runs", json={}).json()
        second = client.post(path + "/runs", json={}).json()
        assert client.get("/api/v1/history").json() == [second, run]
        assert client.post("/auth/logout").status_code == 204
        assert client.get(path).status_code == 401
        subject = "bob"
        login()
        assert client.get("/api/v1/history").json() == []
        assert client.get(path).status_code == 404
        assert client.post(path + "/runs", json={}).status_code == 404
        for suffix in ("", "/trace", "/report"):
            assert client.get("/api/v1/runs/" + run["run_id"] + suffix).status_code == 404
        assert client.post("/auth/logout").status_code == 204
        subject = "alice"
        login()
        assert client.get("/api/v1/history").json() == [second, run]
