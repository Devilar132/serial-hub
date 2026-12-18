"""Autenticação e rotas protegidas."""


def test_home_redirects_to_login_when_anonymous(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303
    assert r.headers["location"] == "/login"


def test_login_page_renders(client):
    r = client.get("/login")
    assert r.status_code == 200
    assert "Serial Hub" in r.text or "Acesso seguro" in r.text


def test_login_success_sets_session(auth_client):
    r = auth_client.get("/dashboard")
    assert r.status_code == 200
    assert "Dashboard" in r.text


def test_login_wrong_password(client):
    r = client.post(
        "/login",
        data={"username": "Admin", "password": "wrong"},
    )
    assert r.status_code == 401
    assert "inválidos" in r.text.lower()


def test_logout_clears_session(auth_client):
    r = auth_client.post("/logout", follow_redirects=False)
    assert r.status_code == 303
    r = auth_client.get("/dashboard", follow_redirects=False)
    assert r.status_code == 303
    assert "/login" in r.headers["location"]


def test_protected_routes_redirect_anonymous(client):
    for path in ("/dashboard", "/components", "/movements"):
        r = client.get(path, follow_redirects=False)
        assert r.status_code == 303, path
        assert "/login" in r.headers["location"]
