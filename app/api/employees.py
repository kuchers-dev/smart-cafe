from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, StrictBool
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.auth import Identity, identity
from app.db import Resources
from app.models import BlockEvent, Employee

router = APIRouter(
    prefix="/api/employees",
    tags=["Employees"],
)


class Profile(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    subject: str
    username: str
    blocked: bool


class Change(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )

    blocked: StrictBool


async def active(
    request: Request,
    user: Annotated[Identity, Depends(identity)],
) -> Identity:
    db: Resources = request.app.state.resources

    async with db.uow() as session:
        row = await session.get(
            Employee,
            user.sub,
        )

        if row is None:
            stmt = insert(Employee).values(
                subject=user.sub,
                username=user.preferred_username,
            )

            await session.execute(
                stmt.on_conflict_do_nothing(),
            )

            row = await session.get(
                Employee,
                user.sub,
            )

        if row is None or row.blocked:
            raise HTTPException(
                status_code=403,
                detail="Employee blocked",
            )

        row.username = user.preferred_username

    return user


Current = Annotated[
    Identity,
    Depends(active),
]


@router.get("/me")
async def me(user: Current) -> Identity:
    return user


@router.get("")
async def employees(
    request: Request,
    user: Current,
) -> list[Profile]:
    db: Resources = request.app.state.resources

    async with db.uow() as session:
        rows = await session.scalars(
            select(Employee).order_by(
                Employee.username,
            ),
        )

        return [
            Profile.model_validate(row)
            for row in rows
        ]


@router.patch("/{subject}")
async def block(
    subject: str,
    change: Change,
    request: Request,
    user: Current,
) -> Profile:
    if "admin" not in user.cafe_roles:
        raise HTTPException(
            status_code=403,
            detail="Admin required",
        )

    if subject == user.sub:
        raise HTTPException(
            status_code=409,
            detail="Cannot change own access",
        )

    db: Resources = request.app.state.resources

    async with db.uow() as session:
        row = await session.get(
            Employee,
            subject,
            with_for_update=True,
        )

        if row is None:
            raise HTTPException(
                status_code=404,
                detail="Employee not found",
            )

        if row.blocked != change.blocked:
            row.blocked = change.blocked

            session.add(
                BlockEvent(
                    actor=user.sub,
                    target=subject,
                    blocked=row.blocked,
                ),
            )

        return Profile.model_validate(row)