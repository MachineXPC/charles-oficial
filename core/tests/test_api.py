from __future__ import annotations

from typing import Any

from core_helpers import ORIGIN, login

H = {"Origin": ORIGIN}


def test_security_headers_on_api(client: Any) -> None:
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in resp.headers["content-security-policy"]
    assert "server" not in resp.headers


def test_requires_login(client: Any) -> None:
    resp = client.get("/api/v1/overview")
    assert resp.status_code == 401
    assert resp.json()["error"] == "authentication_failed"


def test_login_rejects_cross_site(client: Any) -> None:
    body = {"username": "daniel", "password": "senha-muito-segura"}
    assert client.post("/api/v1/auth/login", json=body).status_code == 403
    assert client.post("/api/v1/auth/login", json=body, headers={"Origin": "https://evil.example"}).status_code == 403


def test_session_cookie_is_hardened(client: Any) -> None:
    resp = client.post("/api/v1/auth/login", json={"username": "daniel", "password": "senha-muito-segura"}, headers=H)
    cookie = resp.headers["set-cookie"]
    assert cookie.startswith("__Host-charles=chs_")
    for flag in ("HttpOnly", "Secure", "SameSite=strict", "Path=/"):
        assert flag in cookie
    assert "Max-Age" not in cookie  # navegador comum: cookie de sessão


def test_kiosk_cookie_persists(client: Any) -> None:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "daniel", "password": "senha-muito-segura", "kiosk": True},
        headers=H,
    )
    assert "Max-Age=2592000" in resp.headers["set-cookie"]


def test_validation_errors_never_echo_input(client: Any) -> None:
    resp = client.post("/api/v1/auth/login", json={"username": "daniel", "password": "", "x": "segredo-123"}, headers=H)
    assert resp.status_code == 422
    assert "segredo-123" not in resp.text and "input" not in resp.json()


def test_body_limit(client: Any) -> None:
    resp = client.post("/api/v1/auth/login", content=b"a" * 70_000, headers={**H, "content-type": "application/json"})
    assert resp.status_code == 413


def test_dashboard_endpoints(client: Any) -> None:
    login(client)
    overview = client.get("/api/v1/overview").json()
    assert overview["demo"] is True and len(overview["nodes"]) == 3
    assert overview["health"]["level"] in {"ok", "warning", "critical", "unknown"}
    network = client.get("/api/v1/network").json()
    assert network["destinations"] and network["home"]["lat"] == -23.55
    storage = client.get("/api/v1/storage").json()
    assert storage["volumes"][0]["used_percent"] is not None
    assert "repositories" not in storage and "gitea" not in storage["failed_sources"]  # Gitea saiu do projeto


def test_state_change_needs_origin_even_with_cookie(client: Any) -> None:
    login(client)
    assert client.post("/api/v1/tasks", json={"title": "x"}).status_code == 403
    assert client.post("/api/v1/tasks", json={"title": "x"}, headers=H).status_code == 201


def test_task_lifecycle(client: Any) -> None:
    login(client)
    created = client.post("/api/v1/tasks", json={"title": "  Testar   API ", "priority": "high"}, headers=H).json()
    assert created["title"] == "Testar API" and created["column"] == "next"
    tid = created["id"]
    moved = client.post(f"/api/v1/tasks/{tid}/move", json={"column": "done"}, headers=H).json()
    assert moved["completed_at"] is not None
    patched = client.patch(f"/api/v1/tasks/{tid}", json={"notes": "ok"}, headers=H).json()
    assert patched["notes"] == "ok"
    assert client.delete(f"/api/v1/tasks/{tid}", headers=H).status_code == 204
    assert client.delete(f"/api/v1/tasks/{tid}", headers=H).status_code == 404
    assert client.post("/api/v1/tasks", json={"title": "x", "column": "lixo"}, headers=H).status_code == 422


def test_lock_flow_and_terminal_gate(client: Any) -> None:
    login(client, kiosk=True)
    assert client.get("/internal/auth/terminal").status_code == 204
    assert client.get("/internal/auth/terminal", headers={"Origin": "https://evil.example"}).status_code == 403

    assert client.post("/api/v1/auth/lock", headers=H).status_code == 200
    assert client.get("/api/v1/overview").status_code == 200  # status continua visível
    assert client.get("/api/v1/tasks").status_code == 423
    assert client.get("/api/v1/network").status_code == 423
    assert client.get("/internal/auth/terminal").status_code == 403
    assert client.get("/api/v1/auth/me").json()["locked"] is True

    wrong = client.post("/api/v1/auth/unlock", json={"secret": "nada"}, headers=H)
    assert wrong.status_code == 401
    ok = client.post("/api/v1/auth/unlock", json={"secret": "senha-muito-segura"}, headers=H)
    assert ok.status_code == 200
    assert client.get("/internal/auth/terminal").status_code == 204


def test_terminal_gate_without_session(client: Any) -> None:
    assert client.get("/internal/auth/terminal").status_code == 401


def test_logout_invalidates_server_side(client: Any) -> None:
    login(client)
    cookie = client.cookies.get("__Host-charles")
    assert client.post("/api/v1/auth/logout", headers=H).status_code == 200
    client.cookies.set("__Host-charles", cookie)  # reutilizar o cookie antigo não funciona
    assert client.get("/api/v1/overview").status_code == 401


def test_bearer_token_scopes(client: Any) -> None:
    token, _ = client.container.auth.create_token("mcp", ["status:read", "tasks:read"], None)
    auth = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/overview", headers=auth).status_code == 200
    assert client.get("/api/v1/tasks", headers=auth).status_code == 200
    assert client.post("/api/v1/tasks", json={"title": "x"}, headers=auth).status_code == 403
    assert client.get("/api/v1/network", headers=auth).status_code == 403
    assert client.post("/api/v1/auth/lock", headers=auth).status_code == 403
    assert client.get("/api/v1/overview", headers={"Authorization": "Bearer chk_falso"}).status_code == 401


def test_docs_disabled_by_default(client: Any) -> None:
    assert client.get("/api/docs").status_code == 404
    assert client.get("/api/openapi.json").status_code == 404
