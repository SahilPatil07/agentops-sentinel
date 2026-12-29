import base64
import hashlib
import secrets
from time import monotonic
from urllib.parse import urlencode

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.base import RequestResponseEndpoint

from agentic_worker.config import Settings
from agentic_worker.domain.models import RunRecord
from agentic_worker.persistence.store import Store, principal

COOKIE = "__Host-sentinel"
FLOW = "__Host-sentinel-login"


def install_workspace(app: FastAPI, settings: Settings, store: Store) -> None:
    origin = settings.workspace_origin
    if not origin:
        return
    import httpx

    callback = origin + "/auth/callback"
    sessions: dict[str, tuple[float, str, str]] = {}
    flows: dict[str, tuple[float, str, str]] = {}

    @app.middleware("http")
    async def authenticate(request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if path in {"/auth/login", "/auth/callback", "/api/v1/health/live", "/api/v1/health/ready"}:
            return await call_next(request)
        session = sessions.get(request.cookies.get(COOKIE, ""))
        if not session or session[0] <= monotonic():
            if path == "/":
                return RedirectResponse("/auth/login", 303)
            return JSONResponse({"message": "Sign in required."}, 401)
        if request.method not in {"GET", "HEAD"} and request.headers.get("origin") != origin:
            return JSONResponse({"message": "Invalid origin."}, 403)
        request.state.username = session[2]
        token = principal.set(session[1])
        try:
            response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
            return response
        finally:
            principal.reset(token)

    @app.get("/auth/login")
    async def login() -> RedirectResponse:
        now = monotonic()
        for registry in (flows, sessions):
            for key, entry in list(registry.items()):
                if entry[0] <= now:
                    del registry[key]
        if len(flows) + len(sessions) >= 2048:
            raise HTTPException(503)
        state, verifier, browser = (secrets.token_urlsafe(48) for _ in range(3))
        flows[browser] = (now + 300, state, verifier)
        digest = hashlib.sha256(verifier.encode()).digest()
        params = urlencode(
            {
                "client_id": settings.hf_client_id,
                "redirect_uri": callback,
                "response_type": "code",
                "scope": "openid profile",
                "state": state,
                "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("="),
                "code_challenge_method": "S256",
            }
        )
        response = RedirectResponse("https://huggingface.co/oauth/authorize?" + params, 303)
        response.set_cookie(FLOW, browser, max_age=300, secure=True, httponly=True)
        return response

    @app.get("/auth/callback")
    async def finish(request: Request, state: str, code: str) -> RedirectResponse:
        flow = flows.pop(request.cookies.get(FLOW, ""), None)
        if not flow or flow[0] <= monotonic() or state != flow[1] or not code:
            raise HTTPException(400)
        try:
            async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
                token = await client.post(
                    "https://huggingface.co/oauth/token",
                    data={
                        "client_id": settings.hf_client_id,
                        "redirect_uri": callback,
                        "code_verifier": flow[2],
                        "code": code,
                        "grant_type": "authorization_code",
                    },
                )
                access = token.raise_for_status().json()["access_token"]
                if not isinstance(access, str) or not access:
                    raise HTTPException(502)
                profile = await client.get(
                    "https://huggingface.co/oauth/userinfo",
                    headers={"Authorization": f"Bearer {access}"},
                )
                user = profile.raise_for_status().json()
                subject, name = user["sub"], user["preferred_username"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise HTTPException(502) from None
        if not all(isinstance(v, str) and v.strip() and len(v) <= 96 for v in (subject, name)):
            raise HTTPException(502)
        key = secrets.token_urlsafe(48)
        sessions.pop(request.cookies.get(COOKIE, ""), None)
        sessions[key] = (monotonic() + 3600, "hf:" + subject, name)
        response = RedirectResponse("/", 303, headers={"Referrer-Policy": "no-referrer"})
        response.delete_cookie(FLOW, secure=True, httponly=True)
        response.set_cookie(COOKIE, key, max_age=3600, secure=True, httponly=True)
        return response

    @app.get("/auth/me")
    async def me(request: Request) -> dict[str, str]:
        return {"username": request.state.username}

    @app.post("/auth/logout")
    async def logout(request: Request) -> Response:
        sessions.pop(request.cookies[COOKIE], None)
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, secure=True, httponly=True)
        return response

    @app.get("/api/v1/history")
    def history() -> list[RunRecord]:
        return store.history(25)
