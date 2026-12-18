"""Admin: gestão de usuários."""


def test_users_list_admin(auth_client):
    r = auth_client.get("/users")
    assert r.status_code == 200
    assert "Admin" in r.text


def test_create_user(auth_client):
    r = auth_client.post(
        "/users",
        data={
            "name": "Operador Teste",
            "username": "operador_test",
            "password": "1234",
            "role": "operator",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    listing = auth_client.get("/users")
    assert "operador_test" in listing.text
