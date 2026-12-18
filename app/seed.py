from sqlalchemy import inspect, select, text

from app.auth import hash_password
from app.database import SessionLocal, engine
from app.models import Base, Component, User, UserRole
from app.services.versioning import split_legacy_name


def _normalize_legacy_enum_strings() -> None:
    """SQLite legado gravou nomes de enum (ESTOQUE); o app usa os valores (estoque)."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    def _lower_column(table: str, column: str) -> None:
        if table not in tables:
            return
        cols = {c["name"] for c in inspector.get_columns(table)}
        if column not in cols:
            return
        with engine.begin() as conn:
            conn.execute(
                text(f"UPDATE {table} SET {column} = LOWER({column}) WHERE {column} IS NOT NULL")
            )

    _lower_column("components", "status")
    _lower_column("components", "kind")
    _lower_column("status_history", "from_status")
    _lower_column("status_history", "to_status")
    _lower_column("movement_items", "previous_status")
    _lower_column("users", "role")


def _migrate_components_version() -> None:
    inspector = inspect(engine)
    if "components" not in inspector.get_table_names():
        return
    _normalize_legacy_enum_strings()
    columns = {col["name"] for col in inspector.get_columns("components")}
    if "version" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE components ADD COLUMN version VARCHAR(40) DEFAULT '1.0'"))
    columns = {col["name"] for col in inspector.get_columns("components")}
    if "kind" not in columns:
        with engine.begin() as conn:
            conn.execute(
                text("ALTER TABLE components ADD COLUMN kind VARCHAR(20) DEFAULT 'hardware' NOT NULL")
            )
    columns = {col["name"] for col in inspector.get_columns("components")}
    if "material_responsible" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE components ADD COLUMN material_responsible VARCHAR(120)"))
    columns = {col["name"] for col in inspector.get_columns("components")}
    if "cost" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE components ADD COLUMN cost NUMERIC(12, 2)"))
    db = SessionLocal()
    try:
        for comp in db.scalars(select(Component).where(Component.version.in_(["1.0", "", None]))):
            if comp.version and comp.version != "1.0":
                continue
            base, ver = split_legacy_name(comp.name)
            if ver != "1.0" or "_V" in comp.name or "_v" in comp.name:
                comp.name = base
                comp.version = ver
        db.commit()
    finally:
        db.close()


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    _migrate_components_version()
    db = SessionLocal()
    try:
        admin = db.scalar(select(User).where(User.username == "Admin"))
        if not admin:
            db.add(
                User(
                    name="Administrador",
                    username="Admin",
                    password_hash=hash_password("Admin"),
                    role=UserRole.ADMIN,
                )
            )
            db.commit()
    finally:
        db.close()
