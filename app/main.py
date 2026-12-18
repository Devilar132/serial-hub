import csv
import io
import os
from datetime import date, datetime, time, timedelta, timezone
from typing import Annotated
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.auth import (
    create_session_token,
    hash_password,
    require_roles,
    verify_password,
)
from app.config import BASE_DIR, SESSION_COOKIE, SESSION_MAX_AGE
from app.database import get_db
from app.models import (
    AuditLog,
    Component,
    ComponentKind,
    ComponentStatus,
    Movement,
    MovementItem,
    MovementStatus,
    MovementType,
    StatusHistory,
    User,
    UserRole,
)
from app.seed import init_db
from app.formatting import format_dt
from app.services.audit import (
    ACTION_GROUPS,
    action_label,
    action_tone,
    component_label,
    component_snapshot,
    diff_snapshots,
    parse_details,
    record_audit,
)
from app.services.components import (
    bulk_apply_patch,
    create_component,
    load_enabled_components,
    parse_optional_cost,
    parse_status,
    soft_delete_component,
    update_component,
)
from app.services.labels import bartender_csv, bartender_filename, parse_id_list
from app.services.movements import add_components_to_movement, cancel_movement, confirm_movement
from app.services.serial_number import parse_component_kind, parse_serial_list
from app.services.versioning import format_version_label
from app.templates import template_ctx, templates

app = FastAPI(title="Serial Hub", version="0.1.0")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "app" / "static")), name="static")


@app.on_event("startup")
def on_startup():
    if not os.getenv("SERIAL_HUB_TESTING"):
        init_db()


def optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    from app.auth import read_session_token

    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    uid = read_session_token(token)
    if not uid:
        return None
    return db.get(User, uid)


def login_required(user: Annotated[User | None, Depends(optional_user)]) -> User:
    if not user:
        raise HTTPException(status_code=401)
    return user


@app.get("/", response_class=HTMLResponse)
def home(user: Annotated[User | None, Depends(optional_user)]):
    if user:
        return RedirectResponse("/dashboard", status_code=303)
    return RedirectResponse("/login", status_code=303)


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, user: Annotated[User | None, Depends(optional_user)]):
    if user:
        return RedirectResponse("/dashboard", status_code=303)
    return templates.TemplateResponse("login.html", template_ctx(request, error=None))


@app.post("/login")
def login_submit(
    request: Request,
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
    db: Annotated[Session, Depends(get_db)],
):
    user = db.scalar(select(User).where(User.username == username, User.active.is_(True)))
    if not user or not verify_password(password, user.password_hash):
        record_audit(
            db,
            request,
            None,
            "auth.login_failed",
            f"Tentativa de login recusada para \"{username.strip()[:80]}\"",
            entity_type="auth",
            username=username.strip()[:80],
        )
        db.commit()
        return templates.TemplateResponse(
            "login.html",
            template_ctx(request, error="Usuário ou senha inválidos"),
            status_code=401,
        )
    record_audit(db, request, user, "auth.login", f"{user.name} entrou no sistema", entity_type="auth")
    db.commit()
    token = create_session_token(user.id)
    response = RedirectResponse("/dashboard", status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        samesite="lax",
        max_age=SESSION_MAX_AGE,
    )
    return response


@app.post("/logout")
def logout(
    request: Request,
    user: Annotated[User | None, Depends(optional_user)],
    db: Annotated[Session, Depends(get_db)],
):
    if user:
        record_audit(db, request, user, "auth.logout", f"{user.name} saiu do sistema", entity_type="auth")
        db.commit()
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(
    request: Request,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
):
    total_components = db.scalar(select(func.count()).select_from(Component)) or 0
    in_stock = (
        db.scalar(
            select(func.count())
            .select_from(Component)
            .where(Component.status == ComponentStatus.ESTOQUE)
        )
        or 0
    )
    draft_movements = (
        db.scalar(
            select(func.count())
            .select_from(Movement)
            .where(Movement.status == MovementStatus.DRAFT)
        )
        or 0
    )
    recent = db.scalars(
        select(Movement)
        .options(selectinload(Movement.created_by))
        .order_by(Movement.created_at.desc())
        .limit(8)
    ).all()
    return templates.TemplateResponse(
        "dashboard.html",
        template_ctx(
            request,
            user,
            total_components=total_components,
            in_stock=in_stock,
            draft_movements=draft_movements,
            recent=recent,
        ),
    )


@app.get("/components", response_class=HTMLResponse)
def components_list(
    request: Request,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    q: str = "",
    status: str = "",
    page: int = Query(1, ge=1),
    per_page: int = Query(25, ge=10, le=100),
    batch_ok: int = 0,
    batch_ids: str = "",
    created: int = 0,
    updated: int = 0,
    deleted: int = 0,
    bulk_updated: int = 0,
    bulk_deleted: int = 0,
):
    stmt = select(Component).where(Component.enabled.is_(True))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Component.name.ilike(like),
                Component.version.ilike(like),
                Component.serial_number.ilike(like),
                Component.product_code.ilike(like),
                Component.material_responsible.ilike(like),
            )
        )
    if status:
        try:
            stmt = stmt.where(Component.status == ComponentStatus(status))
        except ValueError:
            pass
    count_stmt = select(func.count(Component.id)).where(Component.enabled.is_(True))
    if q.strip():
        like = f"%{q.strip()}%"
        count_stmt = count_stmt.where(
            or_(
                Component.name.ilike(like),
                Component.version.ilike(like),
                Component.serial_number.ilike(like),
                Component.product_code.ilike(like),
                Component.material_responsible.ilike(like),
            )
        )
    if status:
        try:
            count_stmt = count_stmt.where(Component.status == ComponentStatus(status))
        except ValueError:
            pass
    total = db.scalar(count_stmt) or 0
    items = db.scalars(
        stmt.order_by(Component.id.desc()).offset((page - 1) * per_page).limit(per_page)
    ).all()
    pages = max(1, (total + per_page - 1) // per_page)
    return templates.TemplateResponse(
        "components/list.html",
        template_ctx(
            request,
            user,
            items=items,
            q=q,
            status=status,
            page=page,
            pages=pages,
            total=total,
            per_page=per_page,
            batch_ok=batch_ok,
            batch_ids=",".join(str(i) for i in parse_id_list(batch_ids)),
            created=created,
            updated=updated,
            deleted=deleted,
            bulk_updated=bulk_updated,
            bulk_deleted=bulk_deleted,
        ),
    )


@app.get("/components/new", response_class=HTMLResponse)
def component_new(request: Request, user: Annotated[User, Depends(login_required)]):
    if user.role == UserRole.VIEWER:
        raise HTTPException(status_code=403)
    return templates.TemplateResponse(
        "components/form.html",
        template_ctx(request, user, error=None),
    )


@app.get("/components/batch", response_class=HTMLResponse)
def component_batch_form(request: Request, user: Annotated[User, Depends(login_required)]):
    if user.role == UserRole.VIEWER:
        raise HTTPException(status_code=403)
    return templates.TemplateResponse(
        "components/batch.html",
        template_ctx(request, user, error=None),
    )


@app.post("/components/new")
def component_create(
    request: Request,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    name: Annotated[str, Form()],
    product_code: Annotated[str, Form()],
    ncm: Annotated[int, Form()],
    kind: Annotated[str, Form()] = ComponentKind.HARDWARE.value,
    version: Annotated[str, Form()] = "1.0",
    status: Annotated[str, Form()] = ComponentStatus.ESTOQUE.value,
    material_responsible: Annotated[str, Form()] = "",
    cost: Annotated[str, Form()] = "",
    notes: Annotated[str, Form()] = "",
):
    if user.role == UserRole.VIEWER:
        raise HTTPException(status_code=403)
    comp_status = parse_status(status)
    try:
        parsed_cost = parse_optional_cost(cost)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    component = create_component(
        db,
        user,
        name=name,
        kind=parse_component_kind(kind),
        version=version,
        product_code=product_code,
        ncm=ncm,
        status=comp_status,
        material_responsible=material_responsible or None,
        cost=parsed_cost,
        notes=notes or None,
    )
    record_audit(
        db,
        request,
        user,
        "component.create",
        component_label(component),
        entity_type="component",
        entity_id=component.id,
    )
    db.commit()
    return RedirectResponse(f"/components/{component.id}?created=1", status_code=303)


@app.post("/components/batch")
def component_batch_create(
    request: Request,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    name: Annotated[str, Form()],
    product_code: Annotated[str, Form()],
    ncm: Annotated[int, Form()],
    quantity: Annotated[int, Form()],
    kind: Annotated[str, Form()] = ComponentKind.HARDWARE.value,
    version: Annotated[str, Form()] = "1.0",
    status: Annotated[str, Form()] = ComponentStatus.ESTOQUE.value,
    material_responsible: Annotated[str, Form()] = "",
    cost: Annotated[str, Form()] = "",
    notes: Annotated[str, Form()] = "",
):
    if user.role == UserRole.VIEWER:
        raise HTTPException(status_code=403)
    if quantity < 1 or quantity > 500:
        raise HTTPException(status_code=400, detail="Quantidade deve ser entre 1 e 500")
    comp_status = parse_status(status)
    comp_kind = parse_component_kind(kind)
    try:
        parsed_cost = parse_optional_cost(cost)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    created = [
        create_component(
            db,
            user,
            name=name,
            kind=comp_kind,
            version=version,
            product_code=product_code,
            ncm=ncm,
            status=comp_status,
            material_responsible=material_responsible or None,
            cost=parsed_cost,
            notes=notes or None,
        )
        for _ in range(quantity)
    ]
    first = created[0]
    record_audit(
        db,
        request,
        user,
        "component.batch_create",
        f"{quantity} × {first.name} {format_version_label(first.version)}",
        entity_type="component",
        items=[c.serial_number for c in created],
    )
    db.commit()
    batch_ids = ",".join(str(c.id) for c in created)
    return RedirectResponse(
        f"/components?batch_ok={quantity}&batch_ids={batch_ids}", status_code=303
    )


@app.get("/components/export.csv")
def components_export(
    request: Request,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
):
    rows = db.scalars(select(Component).where(Component.enabled.is_(True)).order_by(Component.id)).all()
    record_audit(
        db,
        request,
        user,
        "component.export",
        f"Exportou {len(rows)} componente(s) em CSV",
        entity_type="component",
    )
    db.commit()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "nome",
            "tipo",
            "versao",
            "codigo",
            "ncm",
            "serial_number",
            "responsavel_material",
            "custo",
            "status",
            "created_at",
        ]
    )
    for c in rows:
        writer.writerow(
            [
                c.name,
                c.kind.value,
                c.version,
                c.product_code,
                c.ncm,
                c.serial_number,
                c.material_responsible or "",
                c.cost if c.cost is not None else "",
                c.status.value,
                c.created_at,
            ]
        )
    buffer.seek(0)
    filename = f"componentes_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/components/labels")
def component_labels(
    request: Request,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    component_ids: list[int] = Query(default=[]),
    ids: str = "",
):
    wanted = list(component_ids) + parse_id_list(ids)
    if not wanted:
        return RedirectResponse("/components", status_code=303)
    if len(wanted) > 500:
        raise HTTPException(status_code=400, detail="Máximo 500 etiquetas por arquivo")
    components = load_enabled_components(db, wanted)
    if not components:
        return RedirectResponse("/components", status_code=303)

    filename = bartender_filename(components)
    record_audit(
        db,
        request,
        user,
        "component.labels",
        f"Exportou {len(components)} etiqueta(s) para o BarTender ({filename})",
        entity_type="component",
        entity_id=components[0].id if len(components) == 1 else None,
        items=[c.serial_number for c in components],
    )
    db.commit()
    return Response(
        content=bartender_csv(components).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _get_active_component(db: Session, component_id: int) -> Component:
    component = db.get(Component, component_id)
    if not component or not component.enabled:
        raise HTTPException(status_code=404)
    return component


def _require_editor(user: User) -> None:
    if user.role == UserRole.VIEWER:
        raise HTTPException(status_code=403)


@app.get("/components/bulk-edit", response_class=HTMLResponse)
def component_bulk_edit_form(
    request: Request,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    component_ids: list[int] = Query(default=[]),
):
    _require_editor(user)
    if not component_ids:
        return RedirectResponse("/components", status_code=303)
    if len(component_ids) > 500:
        raise HTTPException(status_code=400, detail="Máximo 500 componentes por operação")
    components = load_enabled_components(db, component_ids)
    if not components:
        return RedirectResponse("/components", status_code=303)
    return templates.TemplateResponse(
        "components/bulk_edit.html",
        template_ctx(request, user, components=components),
    )


@app.post("/components/bulk-update")
def component_bulk_update(
    request: Request,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    component_ids: Annotated[list[int], Form()] = [],
    name: Annotated[str, Form()] = "",
    version: Annotated[str, Form()] = "",
    product_code: Annotated[str, Form()] = "",
    ncm: Annotated[str, Form()] = "",
    status: Annotated[str, Form()] = "",
    material_responsible: Annotated[str, Form()] = "",
    cost: Annotated[str, Form()] = "",
    notes: Annotated[str, Form()] = "",
    replace_notes: Annotated[str, Form()] = "",
):
    _require_editor(user)
    if not component_ids or len(component_ids) > 500:
        raise HTTPException(status_code=400, detail="Selecione entre 1 e 500 componentes")
    components = load_enabled_components(db, component_ids)
    if not components:
        return RedirectResponse("/components", status_code=303)
    parsed_ncm: int | None = None
    if ncm.strip():
        try:
            parsed_ncm = int(ncm.strip())
        except ValueError:
            raise HTTPException(status_code=400, detail="NCM inválido")
    parsed_status: ComponentStatus | None = None
    if status.strip():
        parsed_status = parse_status(status)
    parsed_cost: float | None = None
    if cost.strip():
        try:
            parsed_cost = parse_optional_cost(cost)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    before = {c.id: component_snapshot(c) for c in components}
    count = bulk_apply_patch(
        db,
        user,
        components,
        name=name.strip() or None,
        version=version.strip() or None,
        product_code=product_code.strip() or None,
        ncm=parsed_ncm,
        status=parsed_status,
        material_responsible=material_responsible.strip() or None,
        cost=parsed_cost,
        notes=notes,
        notes_mode="replace" if replace_notes == "1" else "keep",
    )
    total = len(components)
    for component in components:
        changes = diff_snapshots(before[component.id], component_snapshot(component))
        if not changes:
            continue
        record_audit(
            db,
            request,
            user,
            "component.update",
            f"{component_label(component)} (edição em lote de {total})",
            entity_type="component",
            entity_id=component.id,
            changes=changes,
        )
    db.commit()
    return RedirectResponse(f"/components?bulk_updated={count}", status_code=303)


@app.post("/components/bulk-delete")
def component_bulk_delete(
    request: Request,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    component_ids: Annotated[list[int], Form()] = [],
):
    _require_editor(user)
    if not component_ids or len(component_ids) > 500:
        raise HTTPException(status_code=400, detail="Selecione entre 1 e 500 componentes")
    components = load_enabled_components(db, component_ids)
    total = len(components)
    for component in components:
        soft_delete_component(component)
        record_audit(
            db,
            request,
            user,
            "component.delete",
            f"{component_label(component)} (exclusão em lote de {total})",
            entity_type="component",
            entity_id=component.id,
        )
    db.commit()
    return RedirectResponse(f"/components?bulk_deleted={len(components)}", status_code=303)


@app.get("/components/{component_id:int}/edit", response_class=HTMLResponse)
def component_edit_form(
    request: Request,
    component_id: int,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
):
    _require_editor(user)
    component = _get_active_component(db, component_id)
    return templates.TemplateResponse(
        "components/edit.html",
        template_ctx(request, user, component=component, error=None),
    )


@app.post("/components/{component_id:int}/edit")
def component_update(
    request: Request,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    component_id: int,
    name: Annotated[str, Form()],
    product_code: Annotated[str, Form()],
    ncm: Annotated[int, Form()],
    version: Annotated[str, Form()] = "1.0",
    status: Annotated[str, Form()] = ComponentStatus.ESTOQUE.value,
    material_responsible: Annotated[str, Form()] = "",
    cost: Annotated[str, Form()] = "",
    notes: Annotated[str, Form()] = "",
):
    _require_editor(user)
    component = _get_active_component(db, component_id)
    comp_status = parse_status(status)
    try:
        parsed_cost = parse_optional_cost(cost)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    before = component_snapshot(component)
    update_component(
        db,
        user,
        component,
        name=name,
        version=version,
        product_code=product_code,
        ncm=ncm,
        status=comp_status,
        material_responsible=material_responsible or None,
        cost=parsed_cost,
        notes=notes or None,
    )
    changes = diff_snapshots(before, component_snapshot(component))
    if changes:
        record_audit(
            db,
            request,
            user,
            "component.update",
            component_label(component),
            entity_type="component",
            entity_id=component.id,
            changes=changes,
        )
    db.commit()
    return RedirectResponse(f"/components/{component_id}?updated=1", status_code=303)


@app.post("/components/{component_id:int}/delete")
def component_delete(
    request: Request,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    component_id: int,
):
    _require_editor(user)
    component = _get_active_component(db, component_id)
    soft_delete_component(component)
    record_audit(
        db,
        request,
        user,
        "component.delete",
        component_label(component),
        entity_type="component",
        entity_id=component.id,
    )
    db.commit()
    return RedirectResponse("/components?deleted=1", status_code=303)


@app.get("/components/{component_id:int}", response_class=HTMLResponse)
def component_detail(
    request: Request,
    component_id: int,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    created: int = 0,
    updated: int = 0,
):
    component = _get_active_component(db, component_id)
    history = db.scalars(
        select(StatusHistory)
        .where(StatusHistory.component_id == component_id)
        .options(selectinload(StatusHistory.user), selectinload(StatusHistory.movement))
        .order_by(StatusHistory.created_at.desc())
        .limit(50)
    ).all()
    audit_entries = db.scalars(
        select(AuditLog)
        .where(AuditLog.entity_type == "component", AuditLog.entity_id == component_id)
        .options(selectinload(AuditLog.user))
        .order_by(AuditLog.id.desc())
        .limit(50)
    ).all()
    return templates.TemplateResponse(
        "components/detail.html",
        template_ctx(
            request,
            user,
            component=component,
            history=history,
            audit_entries=audit_entries,
            action_label=action_label,
            action_tone=action_tone,
            parse_details=parse_details,
            created=created,
            updated=updated,
        ),
    )


@app.get("/movements", response_class=HTMLResponse)
def movements_list(
    request: Request,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    status: str = "",
    page: int = Query(1, ge=1),
):
    stmt = select(Movement).options(selectinload(Movement.created_by), selectinload(Movement.items))
    if status:
        try:
            stmt = stmt.where(Movement.status == MovementStatus(status))
        except ValueError:
            pass
    per_page = 20
    count_stmt = select(func.count(Movement.id))
    if status:
        try:
            count_stmt = count_stmt.where(Movement.status == MovementStatus(status))
        except ValueError:
            pass
    total = db.scalar(count_stmt) or 0
    items = db.scalars(stmt.order_by(Movement.id.desc()).offset((page - 1) * per_page).limit(per_page)).all()
    pages = max(1, (total + per_page - 1) // per_page)
    return templates.TemplateResponse(
        "movements/list.html",
        template_ctx(request, user, items=items, status=status, page=page, pages=pages),
    )


@app.get("/movements/new", response_class=HTMLResponse)
def movement_new(request: Request, user: Annotated[User, Depends(login_required)]):
    if user.role == UserRole.VIEWER:
        raise HTTPException(status_code=403)
    return templates.TemplateResponse("movements/form.html", template_ctx(request, user, error=None))


@app.post("/movements/new")
def movement_create(
    request: Request,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    movement_type: Annotated[str, Form()],
    description: Annotated[str, Form()],
    notes: Annotated[str, Form()] = "",
    invoice: Annotated[str, Form()] = "",
):
    if user.role == UserRole.VIEWER:
        raise HTTPException(status_code=403)
    try:
        mt = MovementType(movement_type)
    except ValueError as e:
        raise HTTPException(status_code=400, detail="Tipo inválido") from e
    movement = Movement(
        movement_type=mt,
        description=description.strip(),
        notes=notes.strip() or None,
        invoice=invoice.strip() or None,
        created_by_id=user.id,
        status=MovementStatus.DRAFT,
    )
    db.add(movement)
    db.flush()
    record_audit(
        db,
        request,
        user,
        "movement.create",
        _movement_label(movement),
        entity_type="movement",
        entity_id=movement.id,
    )
    db.commit()
    return RedirectResponse(f"/movements/{movement.id}", status_code=303)


@app.get("/movements/{movement_id}", response_class=HTMLResponse)
def movement_detail(
    request: Request,
    movement_id: int,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    q: str = "",
    added: int = 0,
):
    movement = db.scalar(
        select(Movement)
        .where(Movement.id == movement_id)
        .options(
            selectinload(Movement.items).selectinload(MovementItem.component),
            selectinload(Movement.created_by),
        )
    )
    if not movement:
        raise HTTPException(status_code=404)

    available: list[Component] = []
    if movement.status == MovementStatus.DRAFT:
        linked = {item.component_id for item in movement.items}
        stmt = select(Component).where(Component.enabled.is_(True))
        if linked:
            stmt = stmt.where(~Component.id.in_(linked))
        if q.strip():
            like = f"%{q.strip()}%"
            stmt = stmt.where(
                or_(
                    Component.serial_number.ilike(like),
                    Component.name.ilike(like),
                    Component.product_code.ilike(like),
                )
            )
        available = db.scalars(stmt.order_by(Component.id.desc()).limit(30)).all()

    return templates.TemplateResponse(
        "movements/detail.html",
        template_ctx(request, user, movement=movement, available=available, q=q, added=added),
    )


def _movement_label(movement: Movement) -> str:
    label = f"{movement.movement_type.value} — {movement.description}"
    if movement.invoice:
        label += f" (NF {movement.invoice})"
    return label


@app.post("/movements/{movement_id}/add")
def movement_add_items(
    request: Request,
    movement_id: int,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
    component_ids: Annotated[list[int], Form()] = [],
    serials_raw: Annotated[str, Form()] = "",
):
    if user.role == UserRole.VIEWER:
        raise HTTPException(status_code=403)
    movement = db.get(Movement, movement_id)
    if not movement:
        raise HTTPException(status_code=404)

    ids = set(component_ids)
    for sn in parse_serial_list(serials_raw):
        comp = db.scalar(select(Component).where(Component.serial_number == sn))
        if comp:
            ids.add(comp.id)

    added = add_components_to_movement(db, movement, list(ids), user)
    if added:
        record_audit(
            db,
            request,
            user,
            "movement.add_items",
            f"{len(added)} item(ns) em {_movement_label(movement)}",
            entity_type="movement",
            entity_id=movement.id,
            items=[c.serial_number for c in added],
        )
    db.commit()
    return RedirectResponse(f"/movements/{movement_id}?added={len(ids)}", status_code=303)


@app.post("/movements/{movement_id}/confirm")
def movement_confirm(
    request: Request,
    movement_id: int,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
):
    if user.role == UserRole.VIEWER:
        raise HTTPException(status_code=403)
    movement = db.scalar(
        select(Movement)
        .where(Movement.id == movement_id)
        .options(selectinload(Movement.items).selectinload(MovementItem.component))
    )
    if not movement:
        raise HTTPException(status_code=404)
    confirm_movement(db, movement, user)
    record_audit(
        db,
        request,
        user,
        "movement.confirm",
        f"{_movement_label(movement)} · {len(movement.items)} item(ns)",
        entity_type="movement",
        entity_id=movement.id,
        items=[item.component.serial_number for item in movement.items],
    )
    db.commit()
    return RedirectResponse(f"/movements/{movement_id}", status_code=303)


@app.post("/movements/{movement_id}/cancel")
def movement_cancel(
    request: Request,
    movement_id: int,
    user: Annotated[User, Depends(login_required)],
    db: Annotated[Session, Depends(get_db)],
):
    if user.role == UserRole.VIEWER:
        raise HTTPException(status_code=403)
    movement = db.get(Movement, movement_id)
    if not movement:
        raise HTTPException(status_code=404)
    cancel_movement(db, movement)
    record_audit(
        db,
        request,
        user,
        "movement.cancel",
        _movement_label(movement),
        entity_type="movement",
        entity_id=movement.id,
    )
    db.commit()
    return RedirectResponse("/movements", status_code=303)


@app.get("/users", response_class=HTMLResponse)
def users_list(
    request: Request,
    user: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
    db: Annotated[Session, Depends(get_db)],
):
    users = db.scalars(select(User).order_by(User.username)).all()
    return templates.TemplateResponse("users/list.html", template_ctx(request, user, users=users))


@app.post("/users")
def users_create(
    request: Request,
    user: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
    db: Annotated[Session, Depends(get_db)],
    name: Annotated[str, Form()],
    username: Annotated[str, Form()],
    password: Annotated[str, Form()],
    role: Annotated[str, Form()] = UserRole.OPERATOR.value,
):
    if len(password) < 4:
        raise HTTPException(status_code=400, detail="Senha muito curta")
    if db.scalar(select(User).where(User.username == username)):
        raise HTTPException(status_code=400, detail="Usuário já existe")
    try:
        r = UserRole(role)
    except ValueError:
        r = UserRole.OPERATOR
    new_user = User(
        name=name.strip(),
        username=username.strip(),
        password_hash=hash_password(password),
        role=r,
    )
    db.add(new_user)
    db.flush()
    record_audit(
        db,
        request,
        user,
        "user.create",
        f"{new_user.name} ({new_user.username}) · perfil {r.value}",
        entity_type="user",
        entity_id=new_user.id,
    )
    db.commit()
    return RedirectResponse("/users", status_code=303)


AUDIT_PER_PAGE = 50


def _parse_date(raw: str) -> date | None:
    try:
        return date.fromisoformat(raw.strip()) if raw.strip() else None
    except ValueError:
        return None


def _local_day_start_utc(day: date) -> datetime:
    # O banco grava UTC sem fuso; o filtro vem em datas locais.
    local_start = datetime.combine(day, time.min).astimezone()
    return local_start.astimezone(timezone.utc).replace(tzinfo=None)


def _audit_query(q: str, user_id: int | None, group: str, date_from: str, date_to: str):
    stmt = select(AuditLog)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                AuditLog.summary.ilike(like),
                AuditLog.username.ilike(like),
                AuditLog.details.ilike(like),
                AuditLog.ip.ilike(like),
            )
        )
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if group in ACTION_GROUPS:
        stmt = stmt.where(AuditLog.action.like(f"{group}.%"))
    start = _parse_date(date_from)
    if start:
        stmt = stmt.where(AuditLog.created_at >= _local_day_start_utc(start))
    end = _parse_date(date_to)
    if end:
        stmt = stmt.where(AuditLog.created_at < _local_day_start_utc(end + timedelta(days=1)))
    return stmt


@app.get("/audit", response_class=HTMLResponse)
def audit_list(
    request: Request,
    user: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
    db: Annotated[Session, Depends(get_db)],
    q: str = "",
    user_id: str = "",
    group: str = "",
    date_from: str = "",
    date_to: str = "",
    page: int = Query(1, ge=1),
):
    uid = int(user_id) if user_id.strip().isdigit() else None
    stmt = _audit_query(q, uid, group, date_from, date_to)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    entries = db.scalars(
        stmt.options(selectinload(AuditLog.user))
        .order_by(AuditLog.id.desc())
        .offset((page - 1) * AUDIT_PER_PAGE)
        .limit(AUDIT_PER_PAGE)
    ).all()
    pages = max(1, (total + AUDIT_PER_PAGE - 1) // AUDIT_PER_PAGE)

    component_ids = {e.entity_id for e in entries if e.entity_type == "component" and e.entity_id}
    linkable_components = set(
        db.scalars(
            select(Component.id).where(Component.id.in_(component_ids), Component.enabled.is_(True))
        ).all()
    ) if component_ids else set()

    users = db.scalars(select(User).order_by(User.name)).all()
    filters = {
        "q": q,
        "user_id": str(uid or ""),
        "group": group if group in ACTION_GROUPS else "",
        "date_from": date_from,
        "date_to": date_to,
    }
    return templates.TemplateResponse(
        "audit/list.html",
        template_ctx(
            request,
            user,
            entries=entries,
            total=total,
            page=page,
            pages=pages,
            users=users,
            filters=filters,
            filter_query=urlencode({k: v for k, v in filters.items() if v}),
            action_groups=ACTION_GROUPS,
            action_label=action_label,
            action_tone=action_tone,
            parse_details=parse_details,
            linkable_components=linkable_components,
        ),
    )


@app.get("/audit/export.csv")
def audit_export(
    user: Annotated[User, Depends(require_roles(UserRole.ADMIN))],
    db: Annotated[Session, Depends(get_db)],
    q: str = "",
    user_id: str = "",
    group: str = "",
    date_from: str = "",
    date_to: str = "",
):
    uid = int(user_id) if user_id.strip().isdigit() else None
    stmt = _audit_query(q, uid, group, date_from, date_to)
    entries = db.scalars(stmt.order_by(AuditLog.id.desc()).limit(50000)).all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["quando", "usuario", "ip", "acao", "registro", "alteracoes", "itens"])
    for e in entries:
        details = parse_details(e.details)
        changes = "; ".join(
            f"{c.get('field')}: {c.get('from')} -> {c.get('to')}" for c in details.get("changes", [])
        )
        writer.writerow(
            [
                format_dt(e.created_at, "%d/%m/%Y %H:%M:%S"),
                e.username or "",
                e.ip or "",
                action_label(e.action),
                e.summary,
                changes,
                " ".join(details.get("items", [])),
            ]
        )
    filename = f"auditoria_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
    return StreamingResponse(
        iter(["\ufeff" + buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.exception_handler(401)
def unauthorized(request: Request, _exc: HTTPException):
    if request.url.path.startswith("/api"):
        return HTMLResponse("Unauthorized", status_code=401)
    return RedirectResponse("/login", status_code=303)
