import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    op.create_table(
        "menu_epoch",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("value", sa.String(), nullable=False),
    )

    op.create_table(
        "notification_jobs",
        sa.Column(
            "event_id",
            sa.Integer(),
            sa.ForeignKey("order_events.id"),
            primary_key=True,
        ),
        sa.Column(
            "attempts",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "due",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_index(
        "ix_notification_jobs_due",
        "notification_jobs",
        ["due"],
    )

    if op.get_context().dialect.name == "postgresql":
        op.execute(
            "INSERT INTO menu_epoch VALUES (1, gen_random_uuid()::text)"
        )

        op.execute("""
            CREATE FUNCTION cafe_enqueue()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                INSERT INTO notification_jobs(event_id)
                VALUES (NEW.id);

                RETURN NEW;
            END;
            $$
        """)

        op.execute("""
            CREATE TRIGGER cafe_enqueue_event
            AFTER INSERT ON order_events
            FOR EACH ROW
            WHEN (NEW.action IN ('finish', 'complete'))
            EXECUTE FUNCTION cafe_enqueue()
        """)


def downgrade() -> None:
    if op.get_context().dialect.name == "postgresql":
        op.execute("DROP TRIGGER cafe_enqueue_event ON order_events")
        op.execute("DROP FUNCTION cafe_enqueue()")

    op.drop_table("notification_jobs")
    op.drop_table("menu_epoch")