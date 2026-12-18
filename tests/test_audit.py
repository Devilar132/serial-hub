"""Auditoria: registro das ações e tela /audit."""

import json
from urllib.parse import urlparse

from sqlalchemy import select

from app.auth import hash_password
from app.models import AuditLog, User, UserRole


def _create(auth_client, name="AUD_CPU", cost="10,00") -> str:
    r = auth_client.post(
        "/components/new",
        data={
            "name": name,
            "kind": "hardware",
            "version": "1.0",
            "product_code": "AU01",
            "ncm": "90309090",
            "status": "estoque",
            "material_responsible": "Ana",
            "cost": cost,
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    return urlparse(r.headers["location"]).path.rstrip("/").split("/")[-1]


def _actions(db_session) -> list[str]:
    db_session.expire_all()
    return [e.action for e in db_session.scalars(select(AuditLog).order_by(AuditLog.id))]


def test_login_success_and_failure_are_logged(client, db_session):
    client.post("/login", data={"username": "Admin", "password": "errada"}, follow_redirects=False)
    client.post("/login", data={"username": "Admin", "password": "Admin"}, follow_redirects=False)
    entries = db_session.scalars(select(AuditLog).order_by(AuditLog.id)).all()
    assert [e.action for e in entries] == ["auth.login_failed", "auth.login"]
    assert entries[0].user_id is None
    assert entries[0].username == "Admin"
    assert entries[1].user_id is not None


def test_component_update_records_field_diff(auth_client, db_session):
    cid = _create(auth_client)
    auth_client.post(
        f"/components/{cid}/edit",
        data={
            "name": "AUD_CPU",
            "version": "1.0",
            "product_code": "AU01",
            "ncm": "90309090",
            "status": "estoque",
            "material_responsible": "Bruno",
            "cost": "12,50",
        },
        follow_redirects=False,
    )
    db_session.expire_all()
    entry = db_session.scalar(
        select(AuditLog).where(AuditLog.action == "component.update", AuditLog.entity_id == int(cid))
    )
    assert entry is not None
    changes = {c["field"]: (c["from"], c["to"]) for c in json.loads(entry.details)["changes"]}
    assert changes == {
        "Responsável": ("Ana", "Bruno"),
        "Custo": ("R$ 10,00", "R$ 12,50"),
    }

    detail = auth_client.get(f"/components/{cid}")
    assert "Alterações" in detail.text
    assert "Bruno" in detail.text and "R$ 12,50" in detail.text


def test_save_without_changes_is_not_logged(auth_client, db_session):
    cid = _create(auth_client)
    auth_client.post(
        f"/components/{cid}/edit",
        data={
            "name": "AUD_CPU",
            "version": "1.0",
            "product_code": "AU01",
            "ncm": "90309090",
            "status": "estoque",
            "material_responsible": "Ana",
            "cost": "10,00",
        },
        follow_redirects=False,
    )
    assert "component.update" not in _actions(db_session)


def test_bulk_delete_logs_each_component(auth_client, db_session):
    ids = [_create(auth_client, f"AUD_B{i}") for i in range(3)]
    auth_client.post("/components/bulk-delete", data={"component_ids": ids}, follow_redirects=False)
    assert _actions(db_session).count("component.delete") == 3


def test_batch_create_logs_serials(auth_client, db_session):
    auth_client.post(
        "/components/batch",
        data={
            "name": "AUD_LOTE",
            "kind": "software",
            "version": "1.0",
            "product_code": "L1",
            "ncm": "1",
            "quantity": "4",
            "status": "estoque",
        },
        follow_redirects=False,
    )
    db_session.expire_all()
    entry = db_session.scalar(select(AuditLog).where(AuditLog.action == "component.batch_create"))
    items = json.loads(entry.details)["items"]
    assert len(items) == 4
    assert all(len(sn) == 10 for sn in items)


def test_movement_flow_is_logged(auth_client, db_session):
    cid = _create(auth_client, "AUD_MOV")
    r = auth_client.post(
        "/movements/new",
        data={"movement_type": "Venda", "description": "Cliente X", "invoice": "123"},
        follow_redirects=False,
    )
    mid = urlparse(r.headers["location"]).path.rstrip("/").split("/")[-1]
    auth_client.post(f"/movements/{mid}/add", data={"component_ids": [cid]}, follow_redirects=False)
    auth_client.post(f"/movements/{mid}/add", data={"component_ids": [cid]}, follow_redirects=False)
    auth_client.post(f"/movements/{mid}/confirm", follow_redirects=False)
    actions = _actions(db_session)
    assert actions.count("movement.create") == 1
    assert actions.count("movement.add_items") == 1
    assert actions.count("movement.confirm") == 1


def test_audit_page_lists_and_filters(auth_client):
    _create(auth_client, "AUD_FILTRO")
    page = auth_client.get("/audit")
    assert page.status_code == 200
    assert "Componente criado" in page.text
    assert "AUD_FILTRO" in page.text

    only_access = auth_client.get("/audit?group=auth")
    assert "AUD_FILTRO" not in only_access.text
    assert "Login" in only_access.text

    searched = auth_client.get("/audit?q=AUD_FILTRO")
    assert "AUD_FILTRO" in searched.text

    export = auth_client.get("/audit/export.csv?q=AUD_FILTRO")
    assert export.status_code == 200
    assert "AUD_FILTRO" in export.text


def test_audit_page_is_admin_only(client, db_session):
    db_session.add(
        User(name="Op", username="op", password_hash=hash_password("op123"), role=UserRole.OPERATOR)
    )
    db_session.commit()
    client.post("/login", data={"username": "op", "password": "op123"}, follow_redirects=False)
    r = client.get("/audit", follow_redirects=False)
    assert r.status_code in (401, 403, 303)
