import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.create_table(
        "inventory",
        sa.Column(
            "ingredient_id",
            sa.Integer(),
            sa.ForeignKey("ingredients.id"),
            primary_key=True,
        ),
        sa.Column(
            "total",
            sa.Numeric(12, 3),
            nullable=False,
        ),
        sa.Column(
            "reserved",
            sa.Numeric(12, 3),
            nullable=False,
        ),
        sa.CheckConstraint(
            "total >= reserved AND reserved >= 0",
        ),
    )

    op.create_table(
        "manual_stops",
        sa.Column(
            "dish_id",
            sa.Integer(),
            sa.ForeignKey("dishes.id"),
            primary_key=True,
        ),
        sa.Column(
            "reason",
            sa.String(),
            nullable=False,
        ),
    )

    op.create_table(
        "stock_movements",
        sa.Column(
            "id",
            sa.Integer(),
            primary_key=True,
        ),
        sa.Column(
            "actor",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "kind",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "ingredient_id",
            sa.Integer(),
            sa.ForeignKey("ingredients.id"),
        ),
        sa.Column(
            "dish_id",
            sa.Integer(),
            sa.ForeignKey("dishes.id"),
        ),
        sa.Column(
            "delta",
            sa.Numeric(12, 3),
        ),
        sa.Column(
            "balance",
            sa.Numeric(12, 3),
        ),
        sa.Column(
            "reason",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("stock_movements")

    op.drop_table("manual_stops")

    op.drop_table("inventory")
