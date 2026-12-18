import json

from fastapi import Request
from sqlalchemy.orm import Session

from app.formatting import format_cost
from app.models import AuditLog, Component, User
from app.services.versioning import format_version_label

ACTION_LABELS: dict[str, str] = {
    "auth.login": "Login",
    "auth.login_failed": "Login recusado",
    "auth.logout": "Logout",
    "component.create": "Componente criado",
    "component.batch_create": "Lote criado",
    "component.update": "Componente editado",
    "component.delete": "Componente excluído",
    "component.export": "Exportação CSV",
    "component.labels": "Etiquetas (BarTender)",
    "movement.create": "Movimentação criada",
    "movement.add_items": "Itens adicionados",
    "movement.confirm": "Movimentação confirmada",
    "movement.cancel": "Movimentação cancelada",
    "user.create": "Usuário criado",
}

ACTION_GROUPS: dict[str, str] = {
    "component": "Componentes",
    "movement": "Movimentações",
    "user": "Usuários",
    "auth": "Acesso",
}

# Ações que merecem destaque visual na listagem.
DANGER_ACTIONS = {"component.delete", "movement.cancel", "auth.login_failed"}


def action_label(action: str) -> str:
    return ACTION_LABELS.get(action, action)


def action_tone(action: str) -> str:
    if action in DANGER_ACTIONS:
        return "danger"
    if action.endswith(".create") or action.endswith(".batch_create") or action == "movement.confirm":
        return "success"
    if action.startswith("auth."):
        return "muted"
    return "info"


def component_label(component: Component) -> str:
    return f"{component.name} {format_version_label(component.version)} · SN {component.serial_number}"


def component_snapshot(component: Component) -> dict[str, str]:
    return {
        "Nome": component.name,
        "Versão": format_version_label(component.version),
        "Código": component.product_code,
        "NCM": str(component.ncm),
        "Status": component.status.value,
        "Responsável": component.material_responsible or "—",
        "Custo": format_cost(component.cost),
        "Observações": component.notes or "—",
    }


def diff_snapshots(before: dict[str, str], after: dict[str, str]) -> list[dict[str, str]]:
    return [
        {"field": field, "from": before.get(field, "—"), "to": value}
        for field, value in after.items()
        if before.get(field) != value
    ]


def client_ip(request: Request | None) -> str | None:
    if request is None or request.client is None:
        return None
    return request.client.host


def record_audit(
    db: Session,
    request: Request | None,
    user: User | None,
    action: str,
    summary: str,
    *,
    entity_type: str | None = None,
    entity_id: int | None = None,
    changes: list[dict[str, str]] | None = None,
    items: list[str] | None = None,
    username: str | None = None,
) -> AuditLog:
    details: dict = {}
    if changes:
        details["changes"] = changes
    if items:
        details["items"] = items
    entry = AuditLog(
        user_id=user.id if user else None,
        username=username or (user.username if user else None),
        ip=client_ip(request),
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        summary=summary[:300],
        details=json.dumps(details, ensure_ascii=False) if details else None,
    )
    db.add(entry)
    return entry


def parse_details(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}
