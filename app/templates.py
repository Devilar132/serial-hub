from pathlib import Path

from fastapi.templating import Jinja2Templates

from app.formatting import format_cost, format_cost_input, format_dt
from app.models import ComponentKind, ComponentStatus, MovementStatus, MovementType, UserRole
from app.services.serial_number import serial_length_for
from app.services.versioning import format_version_label


def format_kind_label(kind: ComponentKind) -> str:
    if kind == ComponentKind.SOFTWARE:
        return "Software (SN 10)"
    return "Hardware (SN 7)"


def component_kind_choices() -> list[tuple[str, str]]:
    return [(k.value, format_kind_label(k)) for k in ComponentKind]


templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def template_ctx(request, user=None, **extra):
    base = {
        "request": request,
        "user": user,
        "MovementType": MovementType,
        "MovementStatus": MovementStatus,
        "ComponentStatus": ComponentStatus,
        "ComponentKind": ComponentKind,
        "UserRole": UserRole,
        "format_version_label": format_version_label,
        "format_kind_label": format_kind_label,
        "component_kind_choices": component_kind_choices(),
        "serial_length_for": serial_length_for,
        "format_cost": format_cost,
        "format_cost_input": format_cost_input,
        "format_dt": format_dt,
    }
    base.update(extra)
    return base
