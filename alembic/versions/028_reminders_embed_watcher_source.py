"""Tag embed-watcher reminders so send-time flyer fetch cannot apply to manual rows.

Revision ID: 028_reminders_embed_watcher_source
Revises: 027_agent_nudge_state
Create Date: 2026-12-30

Embed-watcher inserts set source='embed_watcher'. Slash/dashboard creates leave
it NULL. Existing rows that match the watcher's store shape (origin ids set and
destination channel == origin channel) are backfilled so already-stored
reminders whose image_url was cleared still get a flyer at send time.
"""

from typing import Sequence, Union

from alembic import op


revision: str = "028_reminders_embed_watcher_source"
down_revision: Union[str, None] = "027_agent_nudge_state"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE reminders ADD COLUMN IF NOT EXISTS source TEXT")
    op.execute(
        """
        ALTER TABLE reminders DROP CONSTRAINT IF EXISTS reminders_source_check
        """
    )
    op.execute(
        """
        ALTER TABLE reminders
        ADD CONSTRAINT reminders_source_check
        CHECK (source IS NULL OR source = 'embed_watcher')
        """
    )
    # Embed watcher always stored channel_id = origin_channel_id = the
    # announcements channel. Manual /add_reminder with a message link typically
    # sends to a different destination channel, so it is left NULL.
    op.execute(
        """
        UPDATE reminders
        SET source = 'embed_watcher'
        WHERE source IS NULL
          AND origin_message_id IS NOT NULL
          AND origin_channel_id IS NOT NULL
          AND origin_channel_id = channel_id
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE reminders DROP CONSTRAINT IF EXISTS reminders_source_check")
    op.execute("ALTER TABLE reminders DROP COLUMN IF EXISTS source")
