from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from agentic_worker.config import Settings
from agentic_worker.main import create_app


def test_workspace_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    origin = "https://testserver"
    settings = Settings(_env_file=None, hf_client_id="test", workspace_origin=origin)
    subject = "alice"

    async def send(
        self: httpx.AsyncClient, request: httpx.Request, **kwargs: object
    ) -> httpx.Response:
        if request.url.path == "/oauth/token":
            assert b"code_verifier=" in request.content
            return httpx.Response(200, json={"access_token": "fake"}, request=request)
        assert request.url.path == "/oauth/userinfo"
        return httpx.Response(
            200, json={"sub": subject, "preferred_username": subject}, request=request
        )

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    with TestClient(create_app(settings), base_url=origin, follow_redirects=False) as client:

        def login() -> None:
            url = client.get("/auth/login").headers["location"]
            state = parse_qs(urlsplit(url).query)["state"][0]
            path = f"/auth/callback?state={state}&code=test"
            assert client.get(path).status_code == 303
            assert client.get(path).status_code == 400
            assert client.get("/auth/me").json() == {"username": subject}

        assert client.get("/api/v1/history").status_code == 401
        login()
        assert client.post("/auth/logout").status_code == 403
        client.headers["origin"] = origin
        data = dict(title="Demo", description="Extraction fails", service="demo", severity="high")
        incident = client.post("/api/v1/incidents", json=data).json()
        path = "/api/v1/incidents/" + incident["incident_id"]
        run = client.post(path + "/runs", json={}).json()
        assert client.get("/api/v1/history").json() == [run]
        assert client.post("/auth/logout").status_code == 204
        assert client.get(path).status_code == 401
        subject = "bob"
        login()
        assert client.get("/api/v1/history").json() == []
        assert client.get(path).status_code == 404
        assert client.post(path + "/runs", json={}).status_code == 404
        for suffix in ("", "/trace", "/report"):
            assert client.get("/api/v1/runs/" + run["run_id"] + suffix).status_code == 404
