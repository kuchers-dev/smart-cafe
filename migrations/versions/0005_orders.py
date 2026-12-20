import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.create_table(
        "shifts",
        sa.Column(
            "id",
            sa.Integer(),
            primary_key=True,
        ),
        sa.Column(
            "employee_id",
            sa.String(),
            sa.ForeignKey("employees.subject"),
            nullable=False,
        ),
        sa.Column(
            "opened_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "closed_at",
            sa.DateTime(timezone=True),
        ),
    )

    active = sa.text(
        "closed_at IS NULL",
    )

    op.create_index(
        "uq_open_shift",
        "shifts",
        ["employee_id"],
        unique=True,
        postgresql_where=active,
        sqlite_where=active,
    )

    op.create_table(
        "orders",
        sa.Column(
            "id",
            sa.Integer(),
            primary_key=True,
        ),
        sa.Column(
            "shift_id",
            sa.Integer(),
            sa.ForeignKey("shifts.id"),
            nullable=False,
        ),
        sa.Column(
            "kind",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "table_number",
            sa.Integer(),
        ),
        sa.Column(
            "comment",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
        ),
        sa.Column(
            "cancel_reason",
            sa.String(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(kind='hall' AND table_number IS NOT NULL AND table_number>0) OR "
            "(kind='takeaway' AND table_number IS NULL)",
        ),
    )

    op.create_index(
        "ix_orders_shift_id",
        "orders",
        ["shift_id"],
    )

    op.create_table(
        "order_items",
        sa.Column(
            "id",
            sa.Integer(),
            primary_key=True,
        ),
        sa.Column(
            "order_id",
            sa.Integer(),
            sa.ForeignKey("orders.id"),
            nullable=False,
        ),
        sa.Column(
            "dish_id",
            sa.Integer(),
            sa.ForeignKey("dishes.id"),
            nullable=False,
        ),
        sa.Column(
            "name",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "price",
            sa.Numeric(12, 2),
            nullable=False,
        ),
        sa.Column(
            "recipe",
            sa.JSON(),
            nullable=False,
        ),
        sa.Column(
            "quantity",
            sa.Integer(),
            nullable=False,
        ),
        sa.Column(
            "comment",
            sa.String(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "quantity BETWEEN 1 AND 999 AND price > 0",
        ),
    )

    op.create_index(
        "ix_order_items_order_id",
        "order_items",
        ["order_id"],
    )


def downgrade() -> None:
    op.drop_table("order_items")

    op.drop_table("orders")

    op.drop_table("shifts")
