"""user_ai_preferences — per-Discord-user AI review opt-out flags.

Revision ID: 028_user_ai_preferences
Revises: 027_agent_nudge_state
Create Date: 2026-12-31

Global (not per-guild) on/off flags for Grok vision on payment-verification
screenshots and for the AI analysis step of auto-moderation. Default is both
enabled (current behavior). Railway deploys do not run this migration; apply
it with the Alembic CLI before relying on stored opt-outs.
"""

from typing import Sequence, Union

from alembic import op


revision: str = "028_user_ai_preferences"
down_revision: Union[str, None] = "027_agent_nudge_state"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_ai_preferences (
            user_id BIGINT NOT NULL,
            verification_ai_enabled BOOLEAN NOT NULL DEFAULT 't'::boolean,
            automod_ai_enabled BOOLEAN NOT NULL DEFAULT 't'::boolean,
            CONSTRAINT user_ai_preferences_pkey PRIMARY KEY (user_id)
        );
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS user_ai_preferences;")
