"""Componentes: unitário, lote e export."""

from urllib.parse import urlparse


def test_components_list(auth_client):
    r = auth_client.get("/components")
    assert r.status_code == 200
    assert "Componentes" in r.text
    assert "<th>ID</th>" not in r.text
    assert "<th>Versão</th>" in r.text


def test_create_component_flow(auth_client):
    r = auth_client.post(
        "/components/new",
        data={
            "name": "CPU",
            "kind": "hardware",
            "version": "1.2",
            "product_code": "TM9999",
            "ncm": "90309090",
            "status": "estoque",
            "notes": "",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "/components/" in r.headers["location"]

    detail = auth_client.get(r.headers["location"])
    assert detail.status_code == 200
    assert "CPU" in detail.text
    assert "Versão 1.2" in detail.text
    assert "TM9999" in detail.text
    assert len(detail.text.split("sn-chip\">")[1].split("<")[0]) == 7


def test_create_software_serial_length(auth_client):
    r = auth_client.post(
        "/components/new",
        data={
            "name": "APP",
            "kind": "software",
            "version": "1.0",
            "product_code": "SW01",
            "ncm": "90309090",
            "status": "estoque",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    detail = auth_client.get(r.headers["location"])
    sn = detail.text.split("sn-chip\">")[1].split("<")[0]
    assert len(sn) == 10


def test_batch_create(auth_client):
    r = auth_client.post(
        "/components/batch",
        data={
            "name": "LOTE_CPU",
            "kind": "hardware",
            "version": "2.0",
            "product_code": "LT01",
            "ncm": "90309090",
            "quantity": "5",
            "status": "estoque",
            "notes": "",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "batch_ok=5" in r.headers["location"]

    listing = auth_client.get("/components?q=LOTE_CPU")
    assert listing.status_code == 200
    assert "LOTE_CPU" in listing.text
    assert "Versão 2.0" in listing.text


def test_components_export_csv(auth_client):
    auth_client.post(
        "/components/new",
        data={
            "name": "EXP",
            "kind": "software",
            "version": "3.1",
            "product_code": "X1",
            "ncm": "1",
            "status": "estoque",
        },
        follow_redirects=True,
    )
    r = auth_client.get("/components/export.csv")
    assert r.status_code == 200
    assert "text/csv" in r.headers.get("content-type", "")
    body = r.text
    assert "versao" in body
    assert "EXP" in body
    assert "3.1" in body


def test_component_new_and_batch_forms(auth_client):
    assert auth_client.get("/components/new").status_code == 200
    assert auth_client.get("/components/batch").status_code == 200


def _create_via_api(auth_client, name: str = "EDIT_ME") -> str:
    r = auth_client.post(
        "/components/new",
        data={
            "name": name,
            "kind": "hardware",
            "version": "1.0",
            "product_code": "ED01",
            "ncm": "90309090",
            "status": "estoque",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    return urlparse(r.headers["location"]).path


def _component_id_from_path(path: str) -> str:
    return path.rstrip("/").split("/")[-1]


def test_edit_component(auth_client):
    path = _create_via_api(auth_client)
    cid = _component_id_from_path(path)
    assert auth_client.get(f"/components/{cid}/edit").status_code == 200
    r = auth_client.post(
        f"/components/{cid}/edit",
        data={
            "name": "CPU_REV",
            "version": "2.5",
            "product_code": "ED01",
            "ncm": "90309090",
            "status": "prototipo",
            "notes": "ajuste",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    detail = auth_client.get(f"/components/{cid}?updated=1")
    assert "CPU_REV" in detail.text
    assert "Versão 2.5" in detail.text


def test_delete_component(auth_client):
    path = _create_via_api(auth_client, "DEL_ME")
    cid = _component_id_from_path(path)
    r = auth_client.post(f"/components/{cid}/delete", follow_redirects=False)
    assert r.status_code == 303
    assert auth_client.get(f"/components/{cid}").status_code == 404
    listing = auth_client.get("/components?q=DEL_ME")
    assert ">DEL_ME</a>" not in listing.text


def test_bulk_update_and_delete(auth_client):
    ids = []
    for i in range(3):
        path = _create_via_api(auth_client, f"BULK_{i}")
        ids.append(_component_id_from_path(path))

    r = auth_client.post(
        "/components/bulk-update",
        data={
            "component_ids": ids,
            "version": "9.9",
            "status": "estoque",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    listing = auth_client.get("/components?q=BULK_")
    assert "Versão 9.9" in listing.text

    r2 = auth_client.post(
        "/components/bulk-delete",
        data={"component_ids": ids[:2]},
        follow_redirects=False,
    )
    assert r2.status_code == 303
    listing2 = auth_client.get("/components?q=BULK_0")
    assert ">BULK_0</a>" not in listing2.text
