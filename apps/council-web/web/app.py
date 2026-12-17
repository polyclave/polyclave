"""Polyclave council front end.

The web app people use to convene the council and read its decision records, at
https://council.<domain>. It signs people in with Keycloak (authorization code with PKCE, a
confidential client) and keeps only a signed, HTTP-only session cookie in the browser; no token
or key ever reaches the page. Behind it, it talks to the council service inside the cluster with
the council's key, and streams each seat's answer to the page as it arrives.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from pathlib import Path
from typing import Any, AsyncIterator
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("council-web")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)

VERSION = os.environ.get("COUNCIL_WEB_VERSION", "dev")
HERE = Path(__file__).parent
SESSION_COOKIE = "pc_session"
LOGIN_COOKIE = "pc_login"


class Settings:
    def __init__(self, env: dict[str, str] | None = None) -> None:
        e = env if env is not None else dict(os.environ)
        self.public_url = e.get("PUBLIC_URL", "").rstrip("/")
        self.issuer = e.get("OIDC_ISSUER", "").rstrip("/")
        self.internal_issuer = e.get("OIDC_INTERNAL_ISSUER", "").rstrip("/") or self.issuer
        self.client_id = e.get("OIDC_CLIENT_ID", "council-web")
        self.client_secret = e.get("OIDC_CLIENT_SECRET", "")
        self.session_secret = e.get("SESSION_SECRET", "").encode()
        self.council_url = e.get("COUNCIL_URL", "http://council.council.svc:8000").rstrip("/")
        self.council_key = e.get("COUNCIL_API_KEY", "")
        self.required_role = e.get("REQUIRED_ROLE", "workspace-user")
        self.session_hours = float(e.get("SESSION_HOURS", "8"))
        self.theme_url = e.get("THEME_URL", "").rstrip("/")
        # where signing out lands: the platform's shared "signed out" page (Phase 6.2), else ours
        self.post_logout_url = e.get("POST_LOGOUT_URL", "").rstrip("/") or f"{self.public_url}/signed-out"
        missing = [k for k, v in {"PUBLIC_URL": self.public_url, "OIDC_ISSUER": self.issuer,
                                  "OIDC_CLIENT_SECRET": self.client_secret, "SESSION_SECRET": self.session_secret,
                                  "COUNCIL_API_KEY": self.council_key}.items() if not v]
        if missing:
            raise RuntimeError("missing settings: " + ", ".join(missing))
        if len(self.session_secret) < 32:
            raise RuntimeError("SESSION_SECRET must be at least 32 characters")


# ------------------------------------------------------------------ signed cookies

def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(secret: bytes, data: dict[str, Any]) -> str:
    body = _b64(json.dumps(data, separators=(",", ":")).encode())
    mac = _b64(hmac.new(secret, body.encode(), hashlib.sha256).digest())
    return f"{body}.{mac}"


def unsign(secret: bytes, value: str | None) -> dict[str, Any] | None:
    """The cookie's data if its signature is ours and it has not expired, else None."""
    if not value or value.count(".") != 1:
        return None
    body, mac = value.split(".")
    want = _b64(hmac.new(secret, body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(mac, want):
        return None
    try:
        data = json.loads(_unb64(body))
    except ValueError:
        return None
    if not isinstance(data, dict) or float(data.get("exp", 0)) < time.time():
        return None
    return data


def safe_next(path: str | None) -> str:
    """Only a path on this site: never another host (no open redirect)."""
    if not path or not path.startswith("/") or path.startswith("//") or "\\" in path:
        return "/"
    return path


# ------------------------------------------------------------------ the app

def create_app(settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None,
               jwks_client: Any = None) -> FastAPI:
    s = settings or Settings()
    app = FastAPI(title="Polyclave council", version=VERSION, docs_url=None, redoc_url=None, openapi_url=None)
    client = httpx.AsyncClient(transport=transport) if transport else httpx.AsyncClient()
    oidc: dict[str, Any] = {}
    secure = s.public_url.startswith("https://")
    theme_host = f"{urlsplit(s.theme_url).scheme}://{urlsplit(s.theme_url).netloc}" if s.theme_url else ""
    issuer_host = f"{urlsplit(s.issuer).scheme}://{urlsplit(s.issuer).netloc}"
    csp = ("default-src 'self'; script-src 'self'; style-src 'self' " + theme_host +
           "; font-src 'self' " + theme_host + "; img-src 'self' data: " + theme_host + "; connect-src 'self'; frame-ancestors 'none';"
           " base-uri 'none'; object-src 'none'; form-action 'self' " + issuer_host)

    async def discovery() -> dict[str, Any]:
        if not oidc:
            r = await client.get(f"{s.internal_issuer}/.well-known/openid-configuration", timeout=15)
            r.raise_for_status()
            oidc.update(r.json())
        return oidc

    def jwks():
        nonlocal jwks_client
        if jwks_client is None:
            jwks_client = jwt.PyJWKClient(oidc["jwks_uri"], cache_keys=True, lifespan=3600)
        return jwks_client

    def session(request: Request) -> dict[str, Any] | None:
        return unsign(s.session_secret, request.cookies.get(SESSION_COOKIE))

    def need_session(request: Request) -> dict[str, Any]:
        sess = session(request)
        if not sess:
            raise HTTPException(401, "sign in first")
        return sess

    @app.middleware("http")
    async def headers(request: Request, call_next):
        resp: Response = await call_next(request)
        resp.headers["Content-Security-Policy"] = csp
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if secure:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.url.path.startswith("/api/") or request.url.path in ("/", "/run") or request.url.path.startswith("/records/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    # ---------------------------------------------------------------- sign-in

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok", "version": VERSION}

    @app.get("/login")
    async def login(next: str | None = None):
        d = await discovery()
        verifier = secrets.token_urlsafe(48)
        state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        challenge = _b64(hashlib.sha256(verifier.encode()).digest())
        url = d["authorization_endpoint"].replace(s.internal_issuer, s.issuer, 1) + "?" + urlencode({
            "client_id": s.client_id, "response_type": "code", "scope": "openid profile email",
            "redirect_uri": f"{s.public_url}/callback", "state": state, "nonce": nonce,
            "code_challenge": challenge, "code_challenge_method": "S256"})
        resp = RedirectResponse(url, status_code=302)
        resp.set_cookie(LOGIN_COOKIE, sign(s.session_secret, {"state": state, "nonce": nonce, "verifier": verifier,
                        "next": safe_next(next), "exp": time.time() + 600}),
                        max_age=600, httponly=True, secure=secure, samesite="lax", path="/callback")
        return resp

    @app.get("/callback")
    async def callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None):
        pending = unsign(s.session_secret, request.cookies.get(LOGIN_COOKIE))
        if error or not code or not pending or not state or not hmac.compare_digest(state, pending["state"]):
            log.info("sign-in refused: %s", error or "state or code missing")
            return RedirectResponse("/signed-out?reason=failed", status_code=302)
        d = await discovery()
        r = await client.post(d["token_endpoint"], timeout=15, data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": f"{s.public_url}/callback",
            "client_id": s.client_id, "client_secret": s.client_secret, "code_verifier": pending["verifier"]})
        if r.status_code != 200:
            log.warning("token exchange refused: HTTP %s", r.status_code)
            return RedirectResponse("/signed-out?reason=failed", status_code=302)
        tokens = r.json()
        try:
            key = jwks().get_signing_key_from_jwt(tokens["id_token"]).key
            idt = jwt.decode(tokens["id_token"], key, algorithms=["RS256", "ES256", "PS256"],
                             audience=s.client_id, issuer=s.issuer)
            akey = jwks().get_signing_key_from_jwt(tokens["access_token"]).key
            access = jwt.decode(tokens["access_token"], akey, algorithms=["RS256", "ES256", "PS256"],
                                issuer=s.issuer, options={"verify_aud": False})
        except Exception as e:
            log.warning("token check failed: %s", type(e).__name__)
            return RedirectResponse("/signed-out?reason=failed", status_code=302)
        if not hmac.compare_digest(str(idt.get("nonce", "")), pending["nonce"]):
            return RedirectResponse("/signed-out?reason=failed", status_code=302)
        roles = (access.get("realm_access") or {}).get("roles") or []
        if s.required_role not in roles:
            log.info("sign-in refused: %s lacks the role %s", idt.get("preferred_username"), s.required_role)
            resp = RedirectResponse("/signed-out?reason=denied", status_code=302)
            resp.delete_cookie(LOGIN_COOKIE, path="/callback")
            return resp
        sess = {"sub": idt["sub"], "username": idt.get("preferred_username") or idt["sub"],
                "name": idt.get("name") or idt.get("preferred_username") or "", "admin": "platform-admin" in roles,
                "idt": tokens["id_token"], "exp": time.time() + s.session_hours * 3600}
        resp = RedirectResponse(pending["next"], status_code=302)
        resp.delete_cookie(LOGIN_COOKIE, path="/callback")
        resp.set_cookie(SESSION_COOKIE, sign(s.session_secret, sess), max_age=int(s.session_hours * 3600),
                        httponly=True, secure=secure, samesite="lax", path="/")
        log.info("signed in: %s", sess["username"])
        return resp

    @app.get("/logout")
    async def logout(request: Request):
        sess = session(request)
        target = s.post_logout_url
        try:
            d = await discovery()
            end = d.get("end_session_endpoint", "").replace(s.internal_issuer, s.issuer, 1)
        except Exception:
            end = ""
        if end:
            q = {"client_id": s.client_id, "post_logout_redirect_uri": target}
            if sess and sess.get("idt"):
                q["id_token_hint"] = sess["idt"]
            target = end + "?" + urlencode(q)
        resp = RedirectResponse(target, status_code=302)
        resp.delete_cookie(SESSION_COOKIE, path="/")
        return resp

    # ---------------------------------------------------------------- pages

    # the About page's address: the theme lives at <app>/theme
    app_url = s.theme_url[: -len("/theme")] if s.theme_url.endswith("/theme") else s.public_url
    pages = {p.name: p.read_text(encoding="utf-8").replace("__THEME__", s.theme_url or "/static")
             .replace("__APP__", app_url)
             for p in (HERE / "pages").glob("*.html")}

    def page(name: str) -> Response:
        return Response(pages[name], media_type="text/html; charset=utf-8")

    def signed_in_page(request: Request, name: str) -> Response:
        if not session(request):
            return RedirectResponse("/login?" + urlencode({"next": request.url.path + (
                "?" + request.url.query if request.url.query else "")}), status_code=302)
        return page(name)

    @app.get("/")
    async def home(request: Request):
        return signed_in_page(request, "index.html")

    @app.get("/run")
    async def run_page(request: Request):
        return signed_in_page(request, "run.html")

    @app.get("/records/{run_id}")
    async def record_page(request: Request, run_id: str):
        return signed_in_page(request, "record.html")

    @app.get("/signed-out")
    async def signed_out():
        return page("signed-out.html")

    # Unknown pages get the Polyclave "not found" page (Phase 6.3); the API keeps JSON errors.
    @app.exception_handler(StarletteHTTPException)
    async def not_found(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 404 and not request.url.path.startswith("/api/"):
            r = page("not-found.html")
            r.status_code = 404
            return r
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    # ---------------------------------------------------------------- API (session required)

    council_headers = {"Authorization": f"Bearer {s.council_key}"}

    @app.get("/api/me")
    async def me(request: Request):
        sess = need_session(request)
        return {"name": sess["name"], "username": sess["username"], "admin": sess["admin"], "version": VERSION,
                "theme": s.theme_url}

    @app.get("/api/runs")
    async def runs(request: Request, limit: int = 30):
        need_session(request)
        r = await client.get(f"{s.council_url}/v1/runs", params={"limit": max(1, min(limit, 100))},
                             headers=council_headers, timeout=20)
        return JSONResponse(r.json(), status_code=r.status_code)

    @app.get("/api/runs/{run_id}")
    async def one_run(request: Request, run_id: str):
        need_session(request)
        r = await client.get(f"{s.council_url}/v1/runs/{run_id}", headers=council_headers, timeout=20)
        if r.status_code != 200:
            raise HTTPException(r.status_code if r.status_code in (404,) else 502, "no such record")
        return r.json()

    @app.post("/api/runs")
    async def convene(request: Request):
        sess = need_session(request)
        # same-site only: the page itself, never another site posting with the visitor's cookie
        if request.headers.get("origin") != s.public_url:
            raise HTTPException(403, "requests must come from this site")
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "body is not JSON")
        brief = (body.get("brief") or "").strip()
        if not brief:
            raise HTTPException(400, "write a brief first")
        messages: list[dict[str, str]] = []
        follow = body.get("followUpOf")
        if isinstance(follow, str) and follow:
            prev = await client.get(f"{s.council_url}/v1/runs/{follow}", headers=council_headers, timeout=20)
            if prev.status_code == 200:
                rec = prev.json()
                messages = [m for m in rec.get("brief", []) if m.get("role") in ("user", "assistant")]
                if (rec.get("clerk") or {}).get("ok"):
                    messages.append({"role": "assistant", "content": rec["clerk"]["text"]})
        messages.append({"role": "user", "content": brief})
        user = f"web:{sess['username']}"

        async def relay() -> AsyncIterator[bytes]:
            async with client.stream("POST", f"{s.council_url}/v1/runs", headers=council_headers,
                                     json={"messages": messages, "user": user}, timeout=None) as r:
                if r.status_code != 200:
                    detail = (await r.aread()).decode(errors="replace")[:300]
                    try:
                        detail = json.loads(detail).get("detail", detail)
                    except ValueError:
                        pass
                    yield f"event: error\ndata: {json.dumps({'status': r.status_code, 'detail': detail})}\n\n".encode()
                    return
                async for chunk in r.aiter_bytes():
                    yield chunk

        log.info("council convened by %s", sess["username"])
        return StreamingResponse(relay(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    return app


app = create_app() if os.environ.get("COUNCIL_WEB_NO_APP") != "1" else None
