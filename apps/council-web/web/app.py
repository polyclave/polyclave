"""Polyclave council front end.

The web app people use to convene the council and read its decision records, at
https://council.<domain>. It signs people in with Keycloak (authorization code with PKCE, a
confidential client) and keeps only a signed, HTTP-only session cookie in the browser; no token
or key ever reaches the page. Behind it, it talks to the council service inside the cluster with
the council's key, and streams each seat's answer to the page as it arrives. Each page is served
in the person's look (Phase 7.2): their density and theme, kept by the library service, are written
on <html> before the page leaves the server, so it never paints in the wrong look first.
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
import uuid
from datetime import datetime, timezone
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
# the person's look (Phase 7.2); the library service keeps it and checks it
DENSITIES = ("compact", "comfortable")
THEMES = ("light", "dark", "system")
DEFAULT_LOOK = {"density": "compact", "theme": "light"}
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
        # the library service (ADR 0022): folders, their rules, where records sit, saved briefs
        self.library_url = e.get("LIBRARY_URL", "http://library.library.svc:8000").rstrip("/")
        self.library_key = e.get("LIBRARY_API_KEY", "")
        # the catalog service (ADR 0022): models, prices, typical answers and the month's budget
        self.catalog_url = e.get("CATALOG_URL", "http://catalog.catalog.svc:8000").rstrip("/")
        self.catalog_key = e.get("CATALOG_API_KEY", "")
        self.required_role = e.get("REQUIRED_ROLE", "workspace-user")
        self.session_hours = float(e.get("SESSION_HOURS", "8"))
        self.theme_url = e.get("THEME_URL", "").rstrip("/")
        # where signing out lands: the platform's shared "signed out" page (Phase 6.2), else ours
        self.post_logout_url = e.get("POST_LOGOUT_URL", "").rstrip("/") or f"{self.public_url}/signed-out"
        missing = [k for k, v in {"PUBLIC_URL": self.public_url, "OIDC_ISSUER": self.issuer,
                                  "OIDC_CLIENT_SECRET": self.client_secret, "SESSION_SECRET": self.session_secret,
                                  "COUNCIL_API_KEY": self.council_key, "LIBRARY_API_KEY": self.library_key,
                                  "CATALOG_API_KEY": self.catalog_key}.items() if not v]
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
        if (request.url.path.startswith(("/api/", "/records/", "/folders/"))
                or request.url.path in ("/", "/run", "/new")):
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
        amr = idt.get("amr") or access.get("amr") or []
        sess = {"sub": idt["sub"], "username": idt.get("preferred_username") or idt["sub"],
                "name": idt.get("name") or idt.get("preferred_username") or "", "admin": "platform-admin" in roles,
                "email": idt.get("email") or "",
                # how the person signed in, when Keycloak says so (shown in the account menu)
                "passkey": any(str(m).lower() in ("hwk", "webauthn", "passkey", "swk") for m in amr)
                           if isinstance(amr, list) else False,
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

    def page(name: str, look: dict[str, str] | None = None) -> Response:
        html = pages[name]
        if look:
            # only the known values reach the page (the library checks them too)
            density = look.get("density") if look.get("density") in DENSITIES else DEFAULT_LOOK["density"]
            theme = look.get("theme") if look.get("theme") in THEMES else DEFAULT_LOOK["theme"]
            dark = ' class="is-dark"' if theme == "dark" else ""
            html = html.replace('<html lang="en">', f'<html lang="en" data-density="{density}" data-theme="{theme}"{dark}>', 1)
        return Response(html, media_type="text/html; charset=utf-8")

    async def look_of(sess: dict[str, Any]) -> dict[str, str]:
        """The person's density and theme; the defaults if the library does not answer, so a page
        always opens."""
        code, got = await call("library", "GET", "/v1/preferences", sess)
        if code != 200 or not isinstance(got, dict):
            return dict(DEFAULT_LOOK)
        return {"density": str(got.get("density")), "theme": str(got.get("theme"))}

    async def signed_in_page(request: Request, name: str) -> Response:
        sess = session(request)
        if not sess:
            return RedirectResponse("/login?" + urlencode({"next": request.url.path + (
                "?" + request.url.query if request.url.query else "")}), status_code=302)
        return page(name, await look_of(sess))

    @app.get("/")
    async def home(request: Request):
        return await signed_in_page(request, "index.html")

    @app.get("/new")
    async def new_page(request: Request):
        return await signed_in_page(request, "new.html")

    @app.get("/folders/{folder_id}")
    async def folder_page(request: Request, folder_id: str):
        return await signed_in_page(request, "folder.html")

    @app.get("/folders/{folder_id}/settings")
    async def settings_page(request: Request, folder_id: str):
        return await signed_in_page(request, "settings.html")

    @app.get("/run")
    async def run_page(request: Request):
        return await signed_in_page(request, "run.html")

    @app.get("/records/{run_id}")
    async def record_page(request: Request, run_id: str):
        return await signed_in_page(request, "record.html")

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
                "theme": s.theme_url, "email": sess.get("email", ""), "passkey": bool(sess.get("passkey")),
                "session_ends": datetime.fromtimestamp(float(sess["exp"]), timezone.utc).isoformat(),
                "session_hours": s.session_hours,
                # the person's own account page in Keycloak: name, passkeys, password, sessions
                "account_url": f"{s.issuer}/account"}

    def person(sess: dict[str, Any]) -> str:
        # who the council service applies folder rules for; set here from the signed-in session,
        # never taken from the browser
        return f"web:{sess['username']}"

    def same_site(request: Request) -> None:
        # changes come from the page itself, never another site posting with the visitor's cookie
        if request.headers.get("origin") != s.public_url:
            raise HTTPException(403, "requests must come from this site")

    library_headers = {"Authorization": f"Bearer {s.library_key}"}
    catalog_headers = {"Authorization": f"Bearer {s.catalog_key}"}
    services = {"council": (s.council_url, council_headers), "library": (s.library_url, library_headers),
                "catalog": (s.catalog_url, catalog_headers)}

    async def call(svc: str, method: str, path: str, sess: dict[str, Any] | None, params: dict[str, Any] | None = None,
                   body: Any = None) -> tuple[int, Any]:
        """One call to an internal service; the person comes from the session, never the page."""
        base, hdrs = services[svc]
        q = {k: v for k, v in (params or {}).items() if v not in (None, "")}
        if sess is not None:
            q["user"] = person(sess)
        try:
            r = await client.request(method, f"{base}{path}", params=q, json=body, headers=hdrs, timeout=20)
        except httpx.HTTPError:
            return 502, {"detail": f"the {svc} service did not answer"}
        try:
            data = r.json()
        except ValueError:
            data = {"detail": f"the {svc} service did not answer"}
        if r.status_code >= 500:
            return 502, {"detail": f"the {svc} service had a problem"}
        return r.status_code, data

    async def relay(svc: str, method: str, path: str, sess: dict[str, Any], params: dict[str, Any] | None = None,
                    body: Any = None) -> JSONResponse:
        code, data = await call(svc, method, path, sess, params, body)
        return JSONResponse(data, status_code=code)

    async def body_of(request: Request) -> dict[str, Any]:
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "body is not JSON")
        if not isinstance(body, dict):
            raise HTTPException(400, "body must be a JSON object")
        return body

    def an_id(value: str) -> str:
        try:
            return str(uuid.UUID(value))
        except ValueError:
            raise HTTPException(404, "not found")

    # the person's look (Phase 7.2): kept by the library, changed from the account menu
    @app.get("/api/preferences")
    async def preferences(request: Request):
        return await relay("library", "GET", "/v1/preferences", need_session(request))

    @app.put("/api/preferences")
    async def change_preferences(request: Request):
        sess = need_session(request)
        same_site(request)
        return await relay("library", "PUT", "/v1/preferences", sess, body=await body_of(request))

    @app.get("/api/library")
    async def library(request: Request):
        return await relay("library", "GET", "/v1/library", need_session(request))

    @app.get("/api/seats")
    async def seats(request: Request):
        need_session(request)
        return await relay("council", "GET", "/v1/seats", None)

    @app.get("/api/models")
    async def models(request: Request, brief_chars: int | None = None):
        need_session(request)
        return await relay("catalog", "GET", "/v1/models", None,
                           {"brief_chars": max(0, min(brief_chars, 100000)) if brief_chars is not None else None})

    @app.get("/api/budget")
    async def budget(request: Request):
        # the month's budget, and what this person's runs cost (the catalog adds you_usd)
        return await relay("catalog", "GET", "/v1/budget", need_session(request))

    def picked(body: dict[str, Any]) -> dict[str, Any]:
        """The seats and models picked on the brief page, passed on as they are shaped; the council
        and the catalog decide whether they are allowed."""
        out: dict[str, Any] = {}
        seats = body.get("seats")
        if isinstance(seats, list):
            out["seats"] = [{"role": str(x.get("role"))[:40], "model": str(x.get("model"))[:120]}
                            for x in seats[:20] if isinstance(x, dict) and x.get("role") and x.get("model")]
        clerk = body.get("clerk")
        if isinstance(clerk, dict) and isinstance(clerk.get("model"), str) and clerk["model"]:
            out["clerk"] = {"model": clerk["model"][:120]}
        if isinstance(body.get("scenario"), str) and body["scenario"]:
            out["scenario"] = body["scenario"][:20]
        return out

    @app.post("/api/estimate")
    async def estimate(request: Request):
        """Price, time and budget before convening, for the seats the folder's rules leave in."""
        sess = need_session(request)
        same_site(request)
        body = await body_of(request)
        folder = body.get("folder_id") if isinstance(body.get("folder_id"), str) and body.get("folder_id") else None
        try:
            chars = max(0, int(body.get("brief_chars") or 0))
        except (TypeError, ValueError):
            raise HTTPException(400, "brief_chars is a number")
        return await relay("council", "POST", "/v1/estimate", None,
                           body={"brief_chars": chars, "folder_id": folder, "user": person(sess),
                                 **picked(body)})

    @app.get("/api/runs")
    async def runs(request: Request, limit: int = 30, offset: int = 0, folder: str = "all",
                   tag: str | None = None, q: str | None = None):
        """A list of records: the library says which ones this person may see in this view, the
        council gives their summaries, the library adds where each one sits."""
        sess = need_session(request)
        code, sel = await call("library", "GET", "/v1/selection", sess, {"folder": folder[:40], "tag": (tag or "")[:40]})
        if code != 200:
            return JSONResponse(sel, status_code=code)
        code, got = await call("council", "POST", "/v1/runs/select", None,
                               body={"ids": sel["ids"], "q": (q or "")[:200], "limit": max(1, min(limit, 100)),
                                     "offset": max(0, offset)})
        if code != 200:
            return JSONResponse(got, status_code=code)
        ids = [r["id"] for r in got["runs"]]
        places = {}
        if ids:
            code, lk = await call("library", "POST", "/v1/placements/lookup", sess, body={"ids": ids})
            places = lk.get("placements", {}) if code == 200 else {}
        out = []
        for r in got["runs"]:
            p = places.get(r["id"])
            if not p:
                continue
            out.append({**r, "folder_id": p["folder_id"], "folder_path": p["path"], "tags": p["tags"],
                        "archived": p["archived"]})
        return {"runs": out, "more": got["more"]}

    @app.patch("/api/runs")
    async def change_runs(request: Request):
        sess = need_session(request)
        same_site(request)
        return await relay("library", "PATCH", "/v1/placements", sess, body=await body_of(request))

    async def record_for(sess: dict[str, Any], run_id: str) -> dict[str, Any]:
        """A record this person may see, with where it sits; 404 otherwise."""
        rid = an_id(run_id)
        code, place = await call("library", "GET", f"/v1/placements/{rid}", sess)
        if code != 200:
            raise HTTPException(404 if code in (404, 400) else 502, "no such record")
        code, rec = await call("council", "GET", f"/v1/runs/{rid}", None)
        if code != 200:
            raise HTTPException(404 if code == 404 else 502, "no such record")
        return {**rec, "folder_id": place["folder_id"], "folder_path": place["path"], "tags": place["tags"],
                "archived": place["archived"], "can_move": place.get("can_move", True)}

    @app.get("/api/runs/{run_id}")
    async def one_run(request: Request, run_id: str):
        return await record_for(need_session(request), run_id)

    # saved councils (Phase 7.1): kept by the library, private to the person
    @app.get("/api/councils")
    async def councils(request: Request):
        return await relay("library", "GET", "/v1/councils", need_session(request))

    @app.post("/api/councils")
    async def new_council(request: Request):
        sess = need_session(request)
        same_site(request)
        return await relay("library", "POST", "/v1/councils", sess, body=await body_of(request))

    @app.patch("/api/councils/{cid}")
    async def change_council(request: Request, cid: str):
        sess = need_session(request)
        same_site(request)
        return await relay("library", "PATCH", f"/v1/councils/{an_id(cid)}", sess, body=await body_of(request))

    @app.delete("/api/councils/{cid}")
    async def remove_council(request: Request, cid: str):
        sess = need_session(request)
        same_site(request)
        return await relay("library", "DELETE", f"/v1/councils/{an_id(cid)}", sess)

    @app.put("/api/runs/{run_id}/calls/{n}")
    async def make_call(request: Request, run_id: str, n: int):
        """The person's call on one point of a record they can see; the council allows it only for
        the person who convened the record."""
        sess = need_session(request)
        same_site(request)
        await record_for(sess, run_id)
        body = await body_of(request)
        return await relay("council", "PUT", f"/v1/runs/{an_id(run_id)}/calls/{max(0, min(n, 99))}", None,
                           body={"user": person(sess), "state": body.get("state"),
                                 "wording": str(body.get("wording") or "")[:400]})

    @app.post("/api/runs/{run_id}/final")
    async def write_final(request: Request, run_id: str):
        sess = need_session(request)
        same_site(request)
        await record_for(sess, run_id)
        return await relay("council", "POST", f"/v1/runs/{an_id(run_id)}/final", None, body={"user": person(sess)})

    @app.post("/api/folders")
    async def new_folder(request: Request):
        sess = need_session(request)
        same_site(request)
        return await relay("library", "POST", "/v1/folders", sess, body=await body_of(request))

    @app.patch("/api/folders/{folder_id}")
    async def change_folder(request: Request, folder_id: str):
        sess = need_session(request)
        same_site(request)
        return await relay("library", "PATCH", f"/v1/folders/{an_id(folder_id)}", sess, body=await body_of(request))

    @app.get("/api/drafts")
    async def drafts(request: Request, folder: str | None = None):
        return await relay("library", "GET", "/v1/drafts", need_session(request), {"folder": an_id(folder) if folder else None})

    @app.post("/api/drafts")
    async def save_draft(request: Request):
        sess = need_session(request)
        same_site(request)
        return await relay("library", "POST", "/v1/drafts", sess, body=await body_of(request))

    @app.delete("/api/drafts/{draft_id}")
    async def delete_draft(request: Request, draft_id: str):
        sess = need_session(request)
        same_site(request)
        return await relay("library", "DELETE", f"/v1/drafts/{an_id(draft_id)}", sess)

    @app.post("/api/runs")
    async def convene(request: Request):
        sess = need_session(request)
        same_site(request)
        body = await body_of(request)
        brief = (body.get("brief") or "").strip()
        if not brief:
            raise HTTPException(400, "write a brief first")
        messages: list[dict[str, str]] = []
        user = person(sess)
        folder = body.get("folder_id") if isinstance(body.get("folder_id"), str) and body.get("folder_id") else None
        follow = body.get("followUpOf")
        if isinstance(follow, str) and follow:
            rec = await record_for(sess, follow)
            folder = rec.get("folder_id")  # a follow-up stays in its record's folder, under its rules
            messages = [m for m in rec.get("brief", []) if m.get("role") in ("user", "assistant")]
            if (rec.get("clerk") or {}).get("ok"):
                messages.append({"role": "assistant", "content": rec["clerk"]["text"]})
        messages.append({"role": "user", "content": brief})
        tags = body.get("tags") if isinstance(body.get("tags"), list) else []
        pick = picked(body)

        async def stream_run() -> AsyncIterator[bytes]:
            async with client.stream("POST", f"{s.council_url}/v1/runs", headers=council_headers,
                                     json={"messages": messages, "user": user, "folder_id": folder,
                                           "tags": tags[:12], **pick}, timeout=None) as r:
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
        return StreamingResponse(stream_run(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    return app


app = create_app() if os.environ.get("COUNCIL_WEB_NO_APP") != "1" else None
