from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Component, ComponentKind, ComponentStatus, StatusHistory, User
from app.services.serial_number import generate_serial
from app.services.versioning import normalize_version


def parse_optional_cost(raw: str | None) -> float | None:
    if raw is None:
        return None
    text = raw.strip().replace("R$", "").replace(" ", "")
    if not text:
        return None
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", ".")
    try:
        value = float(text)
    except ValueError:
        raise ValueError("Custo inválido")
    if value < 0:
        raise ValueError("Custo não pode ser negativo")
    return round(value, 2)


def create_component(
    db: Session,
    user: User,
    *,
    name: str,
    kind: ComponentKind,
    version: str,
    product_code: str,
    ncm: int,
    status: ComponentStatus,
    material_responsible: str | None = None,
    cost: float | None = None,
    notes: str | None = None,
) -> Component:
    serial = generate_serial(db, kind=kind)
    component = Component(
        name=name.strip(),
        kind=kind,
        version=normalize_version(version),
        product_code=product_code.strip(),
        ncm=ncm,
        serial_number=serial,
        status=status,
        material_responsible=(material_responsible.strip() or None) if material_responsible else None,
        cost=cost,
        notes=(notes.strip() or None) if notes else None,
    )
    db.add(component)
    db.flush()
    db.add(
        StatusHistory(
            component_id=component.id,
            from_status=status,
            to_status=status,
            user_id=user.id,
        )
    )
    return component


def parse_status(raw: str) -> ComponentStatus:
    try:
        return ComponentStatus(raw.strip().lower())
    except ValueError:
        return ComponentStatus.ESTOQUE


def update_component(
    db: Session,
    user: User,
    component: Component,
    *,
    name: str,
    version: str,
    product_code: str,
    ncm: int,
    status: ComponentStatus,
    material_responsible: str | None,
    cost: float | None,
    notes: str | None,
) -> Component:
    old_status = component.status
    component.name = name.strip()
    component.version = normalize_version(version)
    component.product_code = product_code.strip()
    component.ncm = ncm
    component.status = status
    component.material_responsible = (
        (material_responsible.strip() or None) if material_responsible else None
    )
    component.cost = cost
    component.notes = (notes.strip() or None) if notes else None
    if status != old_status:
        db.add(
            StatusHistory(
                component_id=component.id,
                from_status=old_status,
                to_status=status,
                user_id=user.id,
            )
        )
    return component


def soft_delete_component(component: Component) -> None:
    component.enabled = False


def load_enabled_components(db: Session, ids: list[int]) -> list[Component]:
    if not ids:
        return []
    unique = list(dict.fromkeys(ids))
    rows = db.scalars(
        select(Component).where(Component.id.in_(unique), Component.enabled.is_(True))
    ).all()
    by_id = {c.id: c for c in rows}
    return [by_id[i] for i in unique if i in by_id]


def bulk_apply_patch(
    db: Session,
    user: User,
    components: list[Component],
    *,
    name: str | None = None,
    version: str | None = None,
    product_code: str | None = None,
    ncm: int | None = None,
    status: ComponentStatus | None = None,
    material_responsible: str | None = None,
    cost: float | None = None,
    notes: str | None = None,
    notes_mode: str = "keep",
) -> int:
    """Atualiza só campos informados. Retorna quantidade alterada."""
    changed = 0
    for component in components:
        touched = False
        if name is not None and name.strip():
            component.name = name.strip()
            touched = True
        if version is not None and version.strip():
            component.version = normalize_version(version)
            touched = True
        if product_code is not None and product_code.strip():
            component.product_code = product_code.strip()
            touched = True
        if ncm is not None:
            component.ncm = ncm
            touched = True
        if status is not None:
            old_status = component.status
            if status != old_status:
                component.status = status
                db.add(
                    StatusHistory(
                        component_id=component.id,
                        from_status=old_status,
                        to_status=status,
                        user_id=user.id,
                    )
                )
            touched = True
        if material_responsible is not None and material_responsible.strip():
            component.material_responsible = material_responsible.strip()
            touched = True
        if cost is not None:
            component.cost = cost
            touched = True
        if notes_mode == "replace":
            component.notes = (notes.strip() or None) if notes else None
            touched = True
        if touched:
            changed += 1
    return changed
