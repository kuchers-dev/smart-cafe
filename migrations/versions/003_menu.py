import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    for table in (
        "categories",
        "tags",
        "ingredients",
        "dishes",
    ):
        columns = [
            sa.Column(
                "id",
                sa.Integer(),
                primary_key=True,
            ),
            sa.Column(
                "name",
                sa.String(100),
                nullable=False,
                unique=True,
            ),
            sa.Column(
                "archived",
                sa.Boolean(),
                nullable=False,
            ),
        ]

        if table == "ingredients":
            columns.extend(
                [
                    sa.Column(
                        "unit",
                        sa.String(3),
                        nullable=False,
                    ),
                    sa.CheckConstraint(
                        "unit IN ('g','ml','pcs')",
                    ),
                ],
            )

        if table == "dishes":
            columns.extend(
                [
                    sa.Column(
                        "category_id",
                        sa.Integer(),
                        sa.ForeignKey("categories.id"),
                        nullable=False,
                    ),
                    sa.Column(
                        "price",
                        sa.Numeric(12, 2),
                        nullable=False,
                    ),
                    sa.Column(
                        "minutes",
                        sa.Integer(),
                        nullable=False,
                    ),
                    sa.Column(
                        "photo_url",
                        sa.String(),
                    ),
                    sa.CheckConstraint(
                        "price > 0",
                    ),
                    sa.CheckConstraint(
                        "minutes > 0",
                    ),
                ],
            )

        op.create_table(
            table,
            *columns,
        )

    op.create_index(
        "ix_dishes_category_id",
        "dishes",
        ["category_id"],
    )

    op.create_table(
        "dish_tags",
        sa.Column(
            "dish_id",
            sa.Integer(),
            sa.ForeignKey("dishes.id"),
            primary_key=True,
        ),
        sa.Column(
            "tag_id",
            sa.Integer(),
            sa.ForeignKey("tags.id"),
            primary_key=True,
        ),
    )

    op.create_table(
        "recipes",
        sa.Column(
            "dish_id",
            sa.Integer(),
            sa.ForeignKey("dishes.id"),
            primary_key=True,
        ),
        sa.Column(
            "ingredient_id",
            sa.Integer(),
            sa.ForeignKey("ingredients.id"),
            primary_key=True,
        ),
        sa.Column(
            "amount",
            sa.Numeric(12, 3),
            nullable=False,
        ),
        sa.CheckConstraint(
            "amount > 0",
        ),
    )


def downgrade() -> None:
    for table in (
        "recipes",
        "dish_tags",
        "dishes",
        "ingredients",
        "tags",
        "categories",
    ):
        op.drop_table(table)
