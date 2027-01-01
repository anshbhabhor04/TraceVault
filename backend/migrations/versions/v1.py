from alembic import op
from app.db import Base, protect

revision = "001"
down_revision = None


def upgrade():
    Base.metadata.create_all(op.get_bind())
    protect(op.get_bind())


def downgrade():
    raise RuntimeError("Restore a backup to preserve chain records.")
