"""store status 200 on successful request attempts

Revision ID: b7e41c9a2d53
Revises: 32da23fd8048
Create Date: 2026-12-14 18:40:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'b7e41c9a2d53'
down_revision: Union[str, Sequence[str], None] = '32da23fd8048'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Backfill data: successful attempts were stored without a status."""
    op.execute(
        "UPDATE request_attempts SET status_code = 200 "
        "WHERE status_code IS NULL AND error IS NULL"
    )


def downgrade() -> None:
    """Restore the empty status on successful attempts."""
    op.execute(
        "UPDATE request_attempts SET status_code = NULL "
        "WHERE status_code = 200 AND error IS NULL"
    )
