import secrets
import string

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Component, ComponentKind

ALPHABET = string.ascii_letters + string.digits

SERIAL_LENGTH: dict[ComponentKind, int] = {
    ComponentKind.HARDWARE: 7,
    ComponentKind.SOFTWARE: 10,
}


def serial_length_for(kind: ComponentKind) -> int:
    return SERIAL_LENGTH[kind]


def parse_component_kind(raw: str) -> ComponentKind:
    value = raw.strip().lower()
    if value in ("software", "sw", "soft"):
        return ComponentKind.SOFTWARE
    return ComponentKind.HARDWARE


def generate_serial(
    db: Session,
    *,
    kind: ComponentKind = ComponentKind.HARDWARE,
    max_attempts: int = 50,
) -> str:
    """SN único: 7 caracteres (hardware) ou 10 (software), como no SNGenerator legado."""
    length = serial_length_for(kind)
    for _ in range(max_attempts):
        candidate = "".join(secrets.choice(ALPHABET) for _ in range(length))
        exists = db.scalar(select(Component.id).where(Component.serial_number == candidate))
        if not exists:
            return candidate
    raise RuntimeError("Não foi possível gerar serial único")


def parse_serial_list(raw: str) -> list[str]:
    parts: list[str] = []
    for line in raw.replace(",", "\n").splitlines():
        token = line.strip()
        if token:
            parts.append(token)
    return parts
