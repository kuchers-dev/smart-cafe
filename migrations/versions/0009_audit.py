import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.create_table(
        "audit_log",
        sa.Column(
            "id",
            sa.Integer(),
            primary_key=True,
        ),
        sa.Column(
            "request_id",
            sa.String(),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "actor",
            sa.String(),
        ),
        sa.Column(
            "method",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "route",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Integer(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )


def downgrade() -> None:
    op.drop_table("audit_log")
