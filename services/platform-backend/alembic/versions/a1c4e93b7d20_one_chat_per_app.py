"""one chat per app

An app has ONE conversation, the same way a workflow does: reopening the app
returns to the thread you were having instead of a blank one beside it. The
predicate carries `scope = 'app'` because a workflow-scoped session also holds
an `app_id` — the app it builds a piece for — and those are not the app's chat.

Duplicates already in the table are collapsed onto the oldest (the one holding
the history) before the index is created; the others are left in place but
lose their app binding, so nothing is deleted and no message disappears.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "a1c4e93b7d20"
down_revision: str | Sequence[str] | None = "c9e4a71f5b28"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE conversation_session AS dupe
           SET app_id = NULL
        WHERE dupe.scope = 'app'
          AND dupe.app_id IS NOT NULL
          AND dupe.id <> (
              SELECT keep.id FROM conversation_session AS keep
              WHERE keep.scope = 'app'
                AND keep.app_id = dupe.app_id
                AND keep.account_id = dupe.account_id
                AND keep.user_id = dupe.user_id
              ORDER BY keep.created_at, keep.id
              LIMIT 1
          )
        """
    )
    op.create_index(
        "uq_conversation_session_user_app",
        "conversation_session",
        ["account_id", "user_id", "app_id"],
        unique=True,
        postgresql_where="app_id IS NOT NULL AND scope = 'app'",
    )


def downgrade() -> None:
    op.drop_index("uq_conversation_session_user_app", table_name="conversation_session")
