from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import (
    MOVEMENT_TARGET_STATUS,
    Component,
    ComponentStatus,
    Movement,
    MovementItem,
    MovementStatus,
    StatusHistory,
    User,
)


def add_components_to_movement(
    db: Session,
    movement: Movement,
    component_ids: list[int],
    user: User,
) -> list[Component]:
    if movement.status != MovementStatus.DRAFT:
        raise HTTPException(status_code=400, detail="Só é possível editar movimentações em rascunho")

    existing = {item.component_id for item in movement.items}
    added: list[Component] = []
    for cid in component_ids:
        if cid in existing:
            continue
        component = db.get(Component, cid)
        if not component or not component.enabled:
            raise HTTPException(status_code=404, detail=f"Componente {cid} não encontrado")
        movement.items.append(
            MovementItem(
                component_id=cid,
                previous_status=component.status,
            )
        )
        existing.add(cid)
        added.append(component)
    return added


def confirm_movement(db: Session, movement: Movement, user: User) -> None:
    if movement.status != MovementStatus.DRAFT:
        raise HTTPException(status_code=400, detail="Movimentação já confirmada ou cancelada")
    if not movement.items:
        raise HTTPException(status_code=400, detail="Adicione ao menos um componente")

    target = MOVEMENT_TARGET_STATUS[movement.movement_type]
    now = datetime.now(timezone.utc)

    for item in movement.items:
        component = item.component
        previous = component.status
        if previous == target:
            continue
        component.status = target
        db.add(
            StatusHistory(
                component_id=component.id,
                from_status=previous,
                to_status=target,
                movement_id=movement.id,
                user_id=user.id,
            )
        )

    movement.status = MovementStatus.CONFIRMED
    movement.confirmed_at = now


def cancel_movement(db: Session, movement: Movement) -> None:
    if movement.status != MovementStatus.DRAFT:
        raise HTTPException(status_code=400, detail="Só rascunhos podem ser cancelados")
    movement.status = MovementStatus.CANCELLED
