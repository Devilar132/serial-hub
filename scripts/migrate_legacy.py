"""Importa componentes do SNGenerator legado (API :85) para o Serial Hub local."""

import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import select

from app.config import LEGACY_API_BASE
from app.database import SessionLocal
from app.models import Component, ComponentKind, ComponentStatus, StatusHistory, User
from app.seed import init_db
from app.services.versioning import split_legacy_name

STATUS_MAP = {
    "estoque": ComponentStatus.ESTOQUE,
    "estoque2m": ComponentStatus.ESTOQUE,
    "locado": ComponentStatus.LOCADO,
    "vendido": ComponentStatus.VENDIDO,
    "descartado": ComponentStatus.DESCARTADO,
    "prototipo": ComponentStatus.PROTOTIPO,
}


def main() -> None:
    init_db()
    db = SessionLocal()
    admin = db.scalar(select(User).where(User.username == "Admin"))
    if not admin:
        print("Execute o app uma vez para criar o usuário Admin.")
        sys.exit(1)

    url = f"{LEGACY_API_BASE.rstrip('/')}/Componente"
    print(f"Buscando {url} …")
    data = httpx.get(url, timeout=120).json()
    created = skipped = 0
    for row in data:
        sn = row.get("serialNumber") or row.get("serial_number")
        if not sn:
            skipped += 1
            continue
        exists = db.scalar(select(Component.id).where(Component.serial_number == sn))
        if exists:
            skipped += 1
            continue
        raw_status = (row.get("status") or "estoque").lower()
        status = STATUS_MAP.get(raw_status, ComponentStatus.ESTOQUE)
        raw_name = row.get("nome") or row.get("name") or "—"
        name, version = split_legacy_name(raw_name)
        sn_clean = sn.strip()
        if len(sn_clean) == 10 and sn_clean.isalnum():
            kind = ComponentKind.SOFTWARE
        else:
            kind = ComponentKind.HARDWARE
        comp = Component(
            name=name,
            kind=kind,
            version=version,
            product_code=row.get("codigo") or row.get("product_code") or "LEGACY",
            ncm=int(row.get("ncm") or 0),
            serial_number=sn,
            status=status,
            enabled=bool(row.get("enabled", True)),
        )
        db.add(comp)
        db.flush()
        db.add(
            StatusHistory(
                component_id=comp.id,
                from_status=status,
                to_status=status,
                user_id=admin.id,
            )
        )
        created += 1
        if created % 200 == 0:
            db.commit()
            print(f"  … {created} importados")
    db.commit()
    print(f"Concluído: {created} criados, {skipped} ignorados.")


if __name__ == "__main__":
    main()
