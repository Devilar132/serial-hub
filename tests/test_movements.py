"""Movimentações: rascunho, vínculo, confirmação."""

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.models import Component, ComponentStatus, Movement, MovementStatus


def _create_component(auth_client, name: str = "MOV_PART") -> None:
    auth_client.post(
        "/components/new",
        data={
            "name": name,
            "kind": "hardware",
            "version": "1.0",
            "product_code": "MV01",
            "ncm": "90309090",
            "status": "estoque",
        },
        follow_redirects=True,
    )


def test_movement_draft_create(auth_client):
    r = auth_client.post(
        "/movements/new",
        data={
            "movement_type": "Venda",
            "description": "Teste venda",
            "notes": "obs",
            "invoice": "NF-1",
        },
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert "/movements/" in r.headers["location"]

    detail = auth_client.get(r.headers["location"])
    assert detail.status_code == 200
    assert "Teste venda" in detail.text
    assert "rascunho" in detail.text.lower()


def test_movement_confirm_updates_component_status(auth_client, db_engine):
    _create_component(auth_client)

    Session = sessionmaker(bind=db_engine)
    db = Session()
    comp = db.scalar(select(Component).where(Component.name == "MOV_PART"))
    sn = comp.serial_number
    db.close()

    r = auth_client.post(
        "/movements/new",
        data={"movement_type": "Venda", "description": "Venda SN", "notes": "", "invoice": ""},
        follow_redirects=False,
    )
    mov_id = r.headers["location"].rstrip("/").split("/")[-1]

    auth_client.post(
        f"/movements/{mov_id}/add",
        data={"serials_raw": sn},
        follow_redirects=True,
    )
    auth_client.post(f"/movements/{mov_id}/confirm", follow_redirects=True)

    db = Session()
    comp = db.scalar(select(Component).where(Component.serial_number == sn))
    mov = db.get(Movement, int(mov_id))
    assert comp.status == ComponentStatus.VENDIDO
    assert mov.status == MovementStatus.CONFIRMED
    db.close()


def test_movement_cancel_draft(auth_client):
    r = auth_client.post(
        "/movements/new",
        data={"movement_type": "Descarte", "description": "Cancel me", "notes": "", "invoice": ""},
        follow_redirects=False,
    )
    mov_id = r.headers["location"].rstrip("/").split("/")[-1]
    cancel = auth_client.post(f"/movements/{mov_id}/cancel", follow_redirects=False)
    assert cancel.status_code == 303

    detail = auth_client.get(f"/movements/{mov_id}")
    assert "cancelada" in detail.text.lower()
