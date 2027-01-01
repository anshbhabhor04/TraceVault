"""Support large images, progress telemetry and immutable copy receipts."""

import sqlalchemy as sa
from alembic import op
from app.db import Receipt

revision = "002"
down_revision = "001"


def upgrade():
    conn = op.get_bind()
    Receipt.__table__.create(conn, checkfirst=True)
    if conn.dialect.name == "postgresql":
        op.alter_column(
            "evidence_items", "size", existing_type=sa.Integer(), type_=sa.BigInteger()
        )
    for table in ["acquisitions", "reports"]:
        existing = {col["name"] for col in sa.inspect(conn).get_columns(table)}
        if "heartbeat" not in existing:
            op.add_column(table, sa.Column("heartbeat", sa.String()))
        if table == "acquisitions" and "telemetry" not in existing:
            op.add_column(table, sa.Column("telemetry", sa.JSON()))


def downgrade():
    raise RuntimeError("Restore a backup to preserve evidence receipts")
