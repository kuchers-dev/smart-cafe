from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    model_validator,
)

Kind = Literal[
    "categories",
    "ingredients",
    "tags",
]

Unit = Literal[
    "g",
    "ml",
    "pcs",
]

Id = Annotated[
    int,
    Field(
        gt=0,
        le=2147483647,
    ),
]


class Input(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )


class Entry(Input):
    name: str = Field(
        min_length=1,
        max_length=100,
    )

    unit: Unit | None = None


class Portion(Input):
    ingredient_id: Id

    amount: Decimal = Field(
        gt=0,
        max_digits=12,
        decimal_places=3,
    )


class DishInput(Input):
    name: str = Field(
        min_length=1,
        max_length=100,
    )

    category_id: Id

    price: Decimal = Field(
        gt=0,
        max_digits=12,
        decimal_places=2,
    )

    minutes: int = Field(
        gt=0,
        le=1440,
    )

    photo_url: HttpUrl | None = None

    tag_ids: list[Id] = Field(
        default_factory=list,
        max_length=50,
    )

    recipe: list[Portion] = Field(
        min_length=1,
        max_length=100,
    )

    @model_validator(mode="after")
    def unique_links(self) -> Self:
        ids = [
            part.ingredient_id
            for part in self.recipe
        ]

        if (
            len(set(ids)) != len(ids)
            or len(set(self.tag_ids)) != len(self.tag_ids)
        ):
            raise ValueError(
                "Duplicate ingredient or tag",
            )

        return self


class Item(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: int

    name: str

    archived: bool

    unit: str | None = None


class Part(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    ingredient: Item

    amount: Decimal


class Card(BaseModel):
    model_config = ConfigDict(
        from_attributes=True,
    )

    id: int

    name: str

    price: Decimal

    minutes: int

    photo_url: str | None

    archived: bool

    category: Item

    tags: list[Item]

    recipe: list[Part]