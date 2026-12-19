from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Named(Base):
    __abstract__ = True

    id: Mapped[int] = mapped_column(
        primary_key=True,
    )

    name: Mapped[str] = mapped_column(
        String(100),
        unique=True,
    )

    archived: Mapped[bool] = mapped_column(
        default=False,
    )


class Category(Named):
    __tablename__ = "categories"


class Tag(Named):
    __tablename__ = "tags"


class Ingredient(Named):
    __tablename__ = "ingredients"

    __table_args__ = (
        CheckConstraint(
            "unit IN ('g','ml','pcs')",
        ),
    )

    unit: Mapped[str] = mapped_column(
        String(3),
    )


class Dish(Named):
    __tablename__ = "dishes"

    __table_args__ = (
        CheckConstraint("price > 0"),
        CheckConstraint("minutes > 0"),
    )

    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id"),
        index=True,
    )

    price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
    )

    minutes: Mapped[int]

    photo_url: Mapped[str | None]

    category: Mapped[Category] = relationship(
        lazy="raise",
    )

    tags: Mapped[list[Tag]] = relationship(
        secondary="dish_tags",
        lazy="raise",
    )

    recipe: Mapped[list["Recipe"]] = relationship(
        lazy="raise",
        cascade="all, delete-orphan",
    )


class DishTag(Base):
    __tablename__ = "dish_tags"

    dish_id: Mapped[int] = mapped_column(
        ForeignKey("dishes.id"),
        primary_key=True,
    )

    tag_id: Mapped[int] = mapped_column(
        ForeignKey("tags.id"),
        primary_key=True,
    )


class Recipe(Base):
    __tablename__ = "recipes"

    __table_args__ = (
        CheckConstraint("amount > 0"),
    )

    dish_id: Mapped[int] = mapped_column(
        ForeignKey("dishes.id"),
        primary_key=True,
    )

    ingredient_id: Mapped[int] = mapped_column(
        ForeignKey("ingredients.id"),
        primary_key=True,
    )

    amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 3),
    )

    ingredient: Mapped[Ingredient] = relationship(
        lazy="raise",
    )