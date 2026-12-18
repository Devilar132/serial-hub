"""Smoke: páginas principais renderizam sem erro 500."""

import pytest

PAGES = [
    "/dashboard",
    "/components",
    "/components/new",
    "/components/batch",
    "/movements",
    "/movements/new",
    "/users",
]

STATIC_ASSETS = [
    "/static/styles.css",
    "/static/mtw-logo.png",
]


@pytest.mark.parametrize("path", PAGES)
def test_authenticated_pages(auth_client, path):
    r = auth_client.get(path)
    assert r.status_code == 200, f"{path} -> {r.status_code}"


@pytest.mark.parametrize("path", STATIC_ASSETS)
def test_static_files(auth_client, path):
    r = auth_client.get(path)
    assert r.status_code == 200


def test_login_has_mtw_logo(client):
    r = client.get("/login")
    assert "mtw-logo.png" in r.text
