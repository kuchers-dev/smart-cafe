from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Employee(Base):
    __tablename__ = "employees"

    subject: Mapped[str] = mapped_column(primary_key=True)

    username: Mapped[str]

    blocked: Mapped[bool] = mapped_column(default=False)


class BlockEvent(Base):
    __tablename__ = "block_events"

    id: Mapped[int] = mapped_column(primary_key=True)

    actor: Mapped[str]

    target: Mapped[str]

    blocked: Mapped[bool]

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class Audit(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)

    request_id: Mapped[str] = mapped_column(unique=True)

    actor: Mapped[str | None]

    method: Mapped[str]

    route: Mapped[str]

    status: Mapped[int]

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
