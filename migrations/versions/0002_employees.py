import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.create_table(
        "employees",
        sa.Column(
            "subject",
            sa.String(),
            primary_key=True,
        ),
        sa.Column(
            "username",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "blocked",
            sa.Boolean(),
            nullable=False,
        ),
    )

    op.create_table(
        "block_events",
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
            "target",
            sa.String(),
            nullable=False,
        ),
        sa.Column(
            "blocked",
            sa.Boolean(),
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
    op.drop_table("block_events")
    op.drop_table("employees")
