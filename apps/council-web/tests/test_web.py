"""Tests for the council front end with a fake Keycloak and a fake council service."""

import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from web import app as webapp

ISSUER = "https://auth.example.com/realms/polyclave"
PUBLIC = "https://council.example.com"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class FakeJwks:
    class K:
        key = KEY.public_key()

    def get_signing_key_from_jwt(self, token):
        return self.K()


def token(claims):
    base = {"iss": ISSUER, "iat": int(time.time()), "exp": int(time.time()) + 300}
    return jwt.encode({**base, **claims}, KEY, algorithm="RS256")


def make(monkeypatch, roles=("workspace-user",)):
    seen = {"council": [], "library": [], "catalog": []}

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url.endswith("/.well-known/openid-configuration"):
            return httpx.Response(200, json={"authorization_endpoint": ISSUER + "/protocol/openid-connect/auth",
                                             "token_endpoint": ISSUER + "/protocol/openid-connect/token",
                                             "end_session_endpoint": ISSUER + "/protocol/openid-connect/logout",
                                             "jwks_uri": ISSUER + "/protocol/openid-connect/certs"})
        if url.endswith("/protocol/openid-connect/token"):
            form = parse_qs(req.content.decode())
            assert form["client_secret"] == ["web-secret"] and form["code_verifier"][0]
            nonce = seen["nonce"]
            return httpx.Response(200, json={
                "id_token": token({"aud": "council-web", "sub": "u-1", "preferred_username": "raj",
                                   "name": "Raj Mars Marni", "nonce": nonce}),
                "access_token": token({"aud": "account", "realm_access": {"roles": list(roles)}})})
        if req.url.host == "council":
            assert req.headers["authorization"] == "Bearer council-key"
            seen["council"].append((req.method, req.url.path, req.content))
            if req.url.path == "/v1/runs" and req.method == "POST":
                return httpx.Response(200, content=b'event: start\ndata: {"id":"r1","seats":[]}\n\nevent: done\ndata: {"id":"r1"}\n\n',
                                      headers={"content-type": "text/event-stream"})
            if req.url.path == "/v1/runs":
                return httpx.Response(200, json={"runs": []})
            if req.url.path == "/v1/runs/11111111-2222-4333-8444-555555555555":
                return httpx.Response(200, json={"brief": [{"role": "user", "content": "first"}],
                                                 "clerk": {"ok": True, "text": "summary one"}})
            if req.url.path == "/v1/runs/select":
                body = json.loads(req.content)
                return httpx.Response(200, json={"runs": [{"id": i, "verdict": "v"} for i in body["ids"]], "more": False})
            if "/calls/" in req.url.path or req.url.path.endswith("/final"):
                return httpx.Response(200, json={"got": json.loads(req.content)})
            if req.url.path == "/v1/estimate":
                body = json.loads(req.content)
                return httpx.Response(200, json={"about_usd": 0.05, "got": body})
            if req.url.path == "/v1/seats":
                return httpx.Response(200, json={"seats": [{"role": "A", "keeps": "nothing"}]})
            return httpx.Response(404, json={"detail": "no such run"})
        if req.url.host == "catalog":
            assert req.headers["authorization"] == "Bearer catalog-key"
            seen["catalog"].append((req.method, req.url.path))
            seen["catalog"].append(("user", req.url.params.get("user")))
            return httpx.Response(200, json={"left_usd": 61.4} if req.url.path == "/v1/budget" else {"models": []})
        if req.url.host == "library":
            assert req.headers["authorization"] == "Bearer library-key"
            seen["library"].append((req.method, req.url.path, req.url.params.get("user")))
            if req.url.path == f"/v1/placements/11111111-2222-4333-8444-555555555555":
                return httpx.Response(200, json={"folder_id": "f-1", "path": "Tensor", "tags": ["t"], "archived": False})
            if req.url.path.startswith("/v1/placements/") and req.method == "GET":
                return httpx.Response(404, json={"detail": "no such record"})
            if req.url.path == "/v1/preferences":
                if seen.get("look_down"):
                    return httpx.Response(503, json={"detail": "down"})
                if req.method == "PUT":
                    return httpx.Response(200, json={**seen.get("look", {}), **json.loads(req.content), "saved": True})
                return httpx.Response(200, json=seen.get("look", {"density": "compact", "theme": "light", "saved": False}))
            if req.url.path == "/v1/selection":
                return httpx.Response(200, json={"ids": ["r-visible", "r-gone"]})
            if req.url.path == "/v1/placements/lookup":
                return httpx.Response(200, json={"placements": {"r-visible": {"folder_id": None, "path": "Unfiled", "tags": [],
                                                                              "archived": False}}})
            return httpx.Response(200, json={"ok": True, "user": req.url.params.get("user")})
        return httpx.Response(500)

    s = webapp.Settings({"PUBLIC_URL": PUBLIC, "OIDC_ISSUER": ISSUER, "OIDC_CLIENT_SECRET": "web-secret",
                         "SESSION_SECRET": "x" * 64, "COUNCIL_URL": "http://council:8000",
                         "COUNCIL_API_KEY": "council-key", "THEME_URL": "https://app.example.com/theme",
                         "LIBRARY_URL": "http://library:8000", "LIBRARY_API_KEY": "library-key",
                         "CATALOG_URL": "http://catalog:8000", "CATALOG_API_KEY": "catalog-key"})
    app = webapp.create_app(s, transport=httpx.MockTransport(handler), jwks_client=FakeJwks())
    return TestClient(app, base_url=PUBLIC), seen


def sign_in(client, seen):
    r = client.get("/login?next=/records/abc", follow_redirects=False)
    q = parse_qs(urlsplit(r.headers["location"]).query)
    pending = webapp.unsign(b"x" * 64, r.cookies.get("pc_login"))
    seen["nonce"] = pending["nonce"]
    return client.get(f"/callback?code=c1&state={q['state'][0]}", follow_redirects=False), q


def test_pages_need_sign_in(monkeypatch):
    client, _ = make(monkeypatch)
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].startswith("/login?next=")
    assert client.get("/api/me").status_code == 401
    assert client.get("/healthz").json()["status"] == "ok"


def test_login_uses_pkce_and_a_short_lived_cookie(monkeypatch):
    client, _ = make(monkeypatch)
    r = client.get("/login", follow_redirects=False)
    loc = r.headers["location"]
    assert loc.startswith(ISSUER + "/protocol/openid-connect/auth?")
    q = parse_qs(urlsplit(loc).query)
    assert q["client_id"] == ["council-web"] and q["code_challenge_method"] == ["S256"]
    assert q["redirect_uri"] == [PUBLIC + "/callback"]
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "Path=/callback" in cookie


def test_sign_in_sets_session_and_returns_to_the_page(monkeypatch):
    client, seen = make(monkeypatch)
    r, _ = sign_in(client, seen)
    assert r.status_code == 302 and r.headers["location"] == "/records/abc"
    assert "pc_session=" in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"]
    me = client.get("/api/me").json()
    assert me["name"] == "Raj Mars Marni" and me["username"] == "raj"
    page = client.get("/")
    assert page.status_code == 200 and "https://app.example.com/theme/polyclave.css" in page.text
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert page.headers["cache-control"] == "no-store"


def test_without_the_role_sign_in_is_refused(monkeypatch):
    client, seen = make(monkeypatch, roles=("offline_access",))
    r, _ = sign_in(client, seen)
    assert r.headers["location"] == "/signed-out?reason=denied"
    assert client.get("/api/me").status_code == 401


def test_a_wrong_state_is_refused(monkeypatch):
    client, seen = make(monkeypatch)
    client.get("/login", follow_redirects=False)
    r = client.get("/callback?code=c1&state=forged", follow_redirects=False)
    assert r.headers["location"] == "/signed-out?reason=failed"


def test_a_tampered_session_is_ignored():
    good = webapp.sign(b"k" * 40, {"sub": "a", "exp": time.time() + 60})
    body, mac = good.split(".")
    assert webapp.unsign(b"k" * 40, good)["sub"] == "a"
    assert webapp.unsign(b"k" * 40, body + "x." + mac) is None
    assert webapp.unsign(b"k" * 40, webapp.sign(b"k" * 40, {"exp": time.time() - 1})) is None


def test_open_redirects_are_refused():
    assert webapp.safe_next("//evil.example") == "/"
    assert webapp.safe_next("https://evil.example") == "/"
    assert webapp.safe_next("/records/1") == "/records/1"


def test_convening_needs_this_site_as_origin_and_relays_the_stream(monkeypatch):
    client, seen = make(monkeypatch)
    sign_in(client, seen)
    bad = client.post("/api/runs", json={"brief": "hi"}, headers={"origin": "https://evil.example"})
    assert bad.status_code == 403
    r = client.post("/api/runs", json={"brief": "Should we?", "followUpOf": "11111111-2222-4333-8444-555555555555", "folder_id": "elsewhere",
                                       "tags": ["q1"]}, headers={"origin": PUBLIC})
    assert r.status_code == 200 and "event: done" in r.text
    method, path, content = seen["council"][-1]
    sent = json.loads(content)
    assert sent["user"] == "web:raj"
    assert [m["content"] for m in sent["messages"]] == ["first", "summary one", "Should we?"]
    # a follow-up stays in the folder of the record it follows, whatever the page sends
    assert sent["folder_id"] == "f-1" and sent["tags"] == ["q1"]


def test_folder_calls_carry_the_signed_in_person_and_changes_need_this_site(monkeypatch):
    client, seen = make(monkeypatch)
    assert client.get("/api/library").status_code == 401
    sign_in(client, seen)
    r = client.get("/api/library?user=web:someone-else")
    assert r.json()["user"] == "web:raj"
    assert client.post("/api/folders", json={"name": "Tensor"}, headers={"origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/folders", json={"name": "Tensor"}, headers={"origin": PUBLIC}).json()["user"] == "web:raj"
    assert client.patch("/api/runs", json={"ids": []}).status_code == 403
    assert client.patch("/api/folders/not-an-id", json={}, headers={"origin": PUBLIC}).status_code == 404
    method, path, who = seen["library"][-1]
    assert (method, path, who) == ("POST", "/v1/folders", "web:raj")
    # the catalog's models and budget; an estimate goes through the council, the person from the session
    assert client.get("/api/budget").json() == {"left_usd": 61.4}
    assert ("user", "web:raj") in seen["catalog"]
    assert client.get("/api/models").json() == {"models": []}
    got = client.post("/api/estimate", json={"brief_chars": 900, "user": "web:someone-else"},
                      headers={"origin": PUBLIC}).json()["got"]
    assert got == {"brief_chars": 900, "folder_id": None, "user": "web:raj"}
    got = client.post("/api/estimate", json={"brief_chars": 9, "seats": [{"role": "A", "model": "m"}, {"role": "B"}, "x"],
                                             "clerk": {"model": "c"}}, headers={"origin": PUBLIC}).json()["got"]
    assert got["seats"] == [{"role": "A", "model": "m"}] and got["clerk"] == {"model": "c"}
    me = client.get("/api/me").json()
    assert me["account_url"].endswith("/account") and me["session_ends"] and "passkey" in me
    assert client.post("/api/estimate", json={"brief_chars": 9}).status_code == 403  # another site
    # a list: the library's selection, the council's summaries, only records the library places
    listed = client.get("/api/runs?folder=all").json()["runs"]
    assert [r["id"] for r in listed] == ["r-visible"] and listed[0]["folder_path"] == "Unfiled"
    # saved councils: the library's, for the person in the session
    n = len(seen["library"])
    assert client.get("/api/councils").status_code == 200
    assert client.post("/api/councils", json={"name": "x"}, headers={"origin": PUBLIC}).status_code == 200
    assert client.patch("/api/councils/11111111-2222-4333-8444-555555555555", json={"default": True},
                        headers={"origin": PUBLIC}).status_code == 200
    assert client.delete("/api/councils/11111111-2222-4333-8444-555555555555", headers={"origin": PUBLIC}).status_code == 200
    assert client.post("/api/councils", json={"name": "x"}).status_code == 403   # another site
    assert [(m, p, u) for m, p, u in seen["library"][n:]] == [
        ("GET", "/v1/councils", "web:raj"), ("POST", "/v1/councils", "web:raj"),
        ("PATCH", "/v1/councils/11111111-2222-4333-8444-555555555555", "web:raj"),
        ("DELETE", "/v1/councils/11111111-2222-4333-8444-555555555555", "web:raj")]
    # calls on points: only on a record this person can see, named from the session
    rid = "11111111-2222-4333-8444-555555555555"
    r = client.put(f"/api/runs/{rid}/calls/1", json={"state": "accepted", "user": "web:x"}, headers={"origin": PUBLIC})
    assert r.status_code == 200 and r.json()["got"] == {"user": "web:raj", "state": "accepted", "wording": ""}
    assert client.post(f"/api/runs/{rid}/final", json={}, headers={"origin": PUBLIC}).json()["got"] == {"user": "web:raj"}
    assert client.put("/api/runs/99999999-2222-4333-8444-555555555555/calls/1", json={"state": "accepted"},
                      headers={"origin": PUBLIC}).status_code == 404
    assert client.put(f"/api/runs/{rid}/calls/1", json={"state": "accepted"}).status_code == 403   # another site
    got = client.post("/api/estimate", json={"brief_chars": 9, "scenario": "full"}, headers={"origin": PUBLIC}).json()["got"]
    assert got["scenario"] == "full"
    # a record the library does not let this person see is not fetched from the council
    n = len(seen["council"])
    assert client.get("/api/runs/99999999-2222-4333-8444-555555555555").status_code == 404
    assert len(seen["council"]) == n
    for page in ("/new", "/folders/11111111-2222-4333-8444-555555555555/settings", "/folders/all", "/folders/unfiled"):
        assert client.get(page).status_code == 200


def test_sign_out_ends_the_keycloak_session(monkeypatch):
    client, seen = make(monkeypatch)
    sign_in(client, seen)
    r = client.get("/logout", follow_redirects=False)
    loc = r.headers["location"]
    assert loc.startswith(ISSUER + "/protocol/openid-connect/logout?")
    q = parse_qs(urlsplit(loc).query)
    assert q["post_logout_redirect_uri"] == [PUBLIC + "/signed-out"] and q["id_token_hint"][0]
    assert 'pc_session=""' in r.headers["set-cookie"] or "Max-Age=0" in r.headers["set-cookie"]


def test_logout_lands_on_the_shared_signed_out_page():
    s = webapp.Settings({"PUBLIC_URL": PUBLIC, "OIDC_ISSUER": ISSUER, "OIDC_CLIENT_SECRET": "x",
                          "SESSION_SECRET": "s" * 40, "COUNCIL_API_KEY": "k", "LIBRARY_API_KEY": "l", "CATALOG_API_KEY": "c",
                          "POST_LOGOUT_URL": "https://app.example.com/signed-out"})
    assert s.post_logout_url == "https://app.example.com/signed-out"
    s2 = webapp.Settings({"PUBLIC_URL": PUBLIC, "OIDC_ISSUER": ISSUER, "OIDC_CLIENT_SECRET": "x",
                           "SESSION_SECRET": "s" * 40, "COUNCIL_API_KEY": "k", "LIBRARY_API_KEY": "l", "CATALOG_API_KEY": "c"})
    assert s2.post_logout_url == PUBLIC + "/signed-out"


def test_unknown_pages_get_the_polyclave_not_found_page(monkeypatch):
    client, _ = make(monkeypatch)
    r = client.get("/no-such-page")
    assert r.status_code == 404 and "There is nothing for you at this address" in r.text
    assert 'href="https://app.example.com/"' in r.text and "frame-ancestors 'none'" in r.headers["content-security-policy"]
    api = client.get("/api/no-such-thing")
    assert api.status_code == 404 and api.headers["content-type"].startswith("application/json")


def test_pages_open_in_the_persons_look(monkeypatch):
    client, seen = make(monkeypatch)
    sign_in(client, seen)
    page = client.get("/")
    assert '<html lang="en" data-density="compact" data-theme="light">' in page.text          # the defaults
    assert "/static/look.css" in page.text and "/static/theme.js" in page.text
    seen["look"] = {"density": "comfortable", "theme": "dark", "saved": True}
    for path in ("/", "/new", "/run", "/records/abc", "/folders/all"):
        assert '<html lang="en" data-density="comfortable" data-theme="dark" class="is-dark">' in client.get(path).text, path
    seen["look"] = {"density": "huge", "theme": "<script>", "saved": True}                        # never echoed
    t = client.get("/").text
    assert 'data-density="compact" data-theme="light">' in t and "<script>\"" not in t
    seen["look_down"] = True                                                                     # the page still opens
    r = client.get("/new")
    assert r.status_code == 200 and 'data-density="compact" data-theme="light">' in r.text
    assert 'data-theme' not in client.get("/signed-out").text                                    # public pages keep their own look


def test_the_look_is_saved_for_the_signed_in_person_from_this_site(monkeypatch):
    client, seen = make(monkeypatch)
    sign_in(client, seen)
    assert client.put("/api/preferences", json={"theme": "system"}).status_code == 403          # no Origin
    r = client.put("/api/preferences", json={"theme": "system"}, headers={"Origin": PUBLIC})
    assert r.status_code == 200 and r.json()["theme"] == "system"
    assert client.get("/api/preferences").json()["density"] == "compact"
    assert ("PUT", "/v1/preferences", "web:raj") in seen["library"]
