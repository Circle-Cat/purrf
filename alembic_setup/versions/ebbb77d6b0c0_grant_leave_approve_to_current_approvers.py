"""grant leave approve to current approvers

Gives leave.approve to everybody a pending leave request waits on, so they keep
reaching it before the nightly employment sync first runs. The sync grants it to
every other Azure manager.

Revision ID: ebbb77d6b0c0
Revises: f320a5c564a7
Create Date: 2026-12-04 02:27:04.711378

"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "ebbb77d6b0c0"
down_revision: Union[str, Sequence[str], None] = "f320a5c564a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(
        """
        INSERT INTO user_permissions (user_id, permission_name, granted_source)
        SELECT DISTINCT lr.approver_user_id, 'leave.approve', 'azure_manager'
        FROM leave_request lr
        WHERE lr.status = 'pending'
          AND NOT EXISTS (
              SELECT 1 FROM user_permissions up
              WHERE up.user_id = lr.approver_user_id
                AND up.permission_name = 'leave.approve'
                AND up.revoked_timestamp IS NULL
          )
        """
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute(
        """
        UPDATE user_permissions
        SET revoked_timestamp = now()
        WHERE permission_name = 'leave.approve'
          AND granted_source = 'azure_manager'
          AND revoked_timestamp IS NULL
        """
    )
