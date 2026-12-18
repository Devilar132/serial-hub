import enum
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _enum_values(enum_cls: type[enum.Enum]) -> list[str]:
    return [member.value for member in enum_cls]


class UserRole(str, enum.Enum):
    ADMIN = "admin"
    OPERATOR = "operator"
    VIEWER = "viewer"


class ComponentKind(str, enum.Enum):
    HARDWARE = "hardware"
    SOFTWARE = "software"


class ComponentStatus(str, enum.Enum):
    ESTOQUE = "estoque"
    LOCADO = "locado"
    VENDIDO = "vendido"
    DESCARTADO = "descartado"
    PROTOTIPO = "prototipo"


class MovementType(str, enum.Enum):
    VENDA = "Venda"
    LOCACAO = "Locação"
    ESTOQUE = "Estoque"
    ESTOQUE_SP = "Estoque SP"
    DESCARTE = "Descarte"
    PROTOTIPO = "Protótipo"


class MovementStatus(str, enum.Enum):
    DRAFT = "rascunho"
    CONFIRMED = "confirmada"
    CANCELLED = "cancelada"


MOVEMENT_TARGET_STATUS: dict[MovementType, ComponentStatus] = {
    MovementType.VENDA: ComponentStatus.VENDIDO,
    MovementType.LOCACAO: ComponentStatus.LOCADO,
    MovementType.ESTOQUE: ComponentStatus.ESTOQUE,
    MovementType.ESTOQUE_SP: ComponentStatus.ESTOQUE,
    MovementType.DESCARTE: ComponentStatus.DESCARTADO,
    MovementType.PROTOTIPO: ComponentStatus.PROTOTIPO,
}


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, values_callable=_enum_values), default=UserRole.OPERATOR
    )
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    movements: Mapped[list["Movement"]] = relationship(back_populates="created_by")


class Component(Base):
    __tablename__ = "components"
    __table_args__ = (UniqueConstraint("serial_number", name="uq_serial_number"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    kind: Mapped[ComponentKind] = mapped_column(
        Enum(ComponentKind, values_callable=_enum_values),
        default=ComponentKind.HARDWARE,
        index=True,
    )
    version: Mapped[str] = mapped_column(String(40), nullable=False, default="1.0", index=True)
    product_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    ncm: Mapped[int] = mapped_column(Integer, nullable=False)
    serial_number: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[ComponentStatus] = mapped_column(
        Enum(ComponentStatus, values_callable=_enum_values),
        default=ComponentStatus.ESTOQUE,
        index=True,
    )
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    material_responsible: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, index=True)
    cost: Mapped[Optional[float]] = mapped_column(Numeric(12, 2), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    movement_items: Mapped[list["MovementItem"]] = relationship(back_populates="component")
    status_history: Mapped[list["StatusHistory"]] = relationship(back_populates="component")


class Movement(Base):
    __tablename__ = "movements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    movement_type: Mapped[MovementType] = mapped_column(Enum(MovementType), nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    invoice: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    status: Mapped[MovementStatus] = mapped_column(
        Enum(MovementStatus), default=MovementStatus.DRAFT, index=True
    )
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    created_by: Mapped["User"] = relationship(back_populates="movements")
    items: Mapped[list["MovementItem"]] = relationship(
        back_populates="movement", cascade="all, delete-orphan"
    )


class MovementItem(Base):
    __tablename__ = "movement_items"
    __table_args__ = (UniqueConstraint("movement_id", "component_id", name="uq_movement_component"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    movement_id: Mapped[int] = mapped_column(ForeignKey("movements.id", ondelete="CASCADE"), nullable=False)
    component_id: Mapped[int] = mapped_column(ForeignKey("components.id"), nullable=False)
    previous_status: Mapped[ComponentStatus] = mapped_column(
        Enum(ComponentStatus, values_callable=_enum_values), nullable=False
    )

    movement: Mapped["Movement"] = relationship(back_populates="items")
    component: Mapped["Component"] = relationship(back_populates="movement_items")


class StatusHistory(Base):
    __tablename__ = "status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    component_id: Mapped[int] = mapped_column(ForeignKey("components.id"), nullable=False, index=True)
    from_status: Mapped[ComponentStatus] = mapped_column(
        Enum(ComponentStatus, values_callable=_enum_values), nullable=False
    )
    to_status: Mapped[ComponentStatus] = mapped_column(
        Enum(ComponentStatus, values_callable=_enum_values), nullable=False
    )
    movement_id: Mapped[Optional[int]] = mapped_column(ForeignKey("movements.id"), nullable=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    component: Mapped["Component"] = relationship(back_populates="status_history")
    user: Mapped["User"] = relationship()
    movement: Mapped[Optional["Movement"]] = relationship()


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    # Snapshot do login: preserva o autor mesmo em tentativas sem usuário válido.
    username: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    ip: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    action: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    entity_type: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)
    entity_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    summary: Mapped[str] = mapped_column(String(300), nullable=False)
    details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    user: Mapped[Optional["User"]] = relationship()
