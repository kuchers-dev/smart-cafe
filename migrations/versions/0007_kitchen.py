import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.create_table(
        "preparations",
        sa.Column("item_id", sa.Integer(), sa.ForeignKey("order_items.id"), primary_key=True),
        sa.Column("station", sa.String(), nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("ready_at", sa.DateTime(timezone=True)),
    )

    if op.get_context().dialect.name == "postgresql":
        op.execute("""
            CREATE FUNCTION cafe_publish() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                PERFORM pg_notify('cafe_orders', json_build_object(
                    'event_id', NEW.id, 'order_id', NEW.order_id,
                    'action', NEW.action, 'status', NEW.response->>'status'
                )::text);
                NEW.published_at := clock_timestamp();
                RETURN NEW;
            END;
            $$
        """)

        op.execute("""
            CREATE TRIGGER cafe_event BEFORE INSERT OR UPDATE OF published_at ON order_events
            FOR EACH ROW WHEN (NEW.published_at IS NULL) EXECUTE FUNCTION cafe_publish()
        """)

        op.execute("UPDATE order_events SET published_at = NULL WHERE published_at IS NULL")


def downgrade() -> None:
    if op.get_context().dialect.name == "postgresql":
        op.execute("DROP TRIGGER cafe_event ON order_events")
        op.execute("DROP FUNCTION cafe_publish()")

    op.drop_table("preparations")
