"""Shared Railway personal-data removal for a Discord user.

Used by ``/delete_my_data``. Never SELECTs journal or reminder body text.

Statements that were added after the original purge list are skipped when the
table or column is absent (one ``information_schema.columns`` lookup). Core
tables from the original list still fail loud if missing.
"""

from __future__ import annotations

import asyncpg

from utils.db_helpers import acquire_safe
from utils.logger import logger

# Discord-scoped identifier columns considered by the schema coverage guard.
USER_LINK_COLUMN_NAMES: frozenset[str] = frozenset(
    {
        "user_id",
        "discord_user_id",
        "created_by",
        "updated_by",
        "changed_by",
        "claimed_by",
        "archived_by",
        "winner_id",
        "resolved_by_user_id",
        "moderator_id",
        "triggered_by",
    }
)

# Rows owned by the requesting user. Deleted (not anonymized).
TABLES_TO_DELETE: tuple[tuple[str, str], ...] = (
    ("alphapy_discord_links", "discord_user_id"),
    ("onboarding", "user_id"),
    ("support_tickets", "user_id"),
    ("audit_logs", "user_id"),
    ("terms_acceptance", "user_id"),
    ("gdpr_acceptance", "user_id"),
    ("gpt_usage", "user_id"),
    ("agent_session_usage", "user_id"),
    ("automod_logs", "user_id"),
    ("automod_user_history", "user_id"),
    ("app_reflections", "user_id"),
    ("growth_checkins", "user_id"),
    ("agent_nudge_state", "discord_user_id"),
    ("invite_tracker", "user_id"),
    ("engagement_badges", "user_id"),
    ("engagement_og_claims", "user_id"),
    ("engagement_participants", "user_id"),
    ("engagement_weekly_messages", "user_id"),
    ("engagement_weekly_results", "user_id"),
    ("engagement_streaks", "user_id"),
    ("verification_tickets", "user_id"),
    ("faq_search_logs", "user_id"),
)

# Shared guild/ops rows: keep the row, clear this user's id.
# reminders.created_by is listed for the coverage guard; message is cleared in a dedicated statement.
NULL_USER_COLUMNS: tuple[tuple[str, str], ...] = (
    ("reminders", "created_by"),
    ("custom_commands", "created_by"),
    ("engagement_challenges", "winner_id"),
    ("verification_tickets", "resolved_by_user_id"),
    ("support_tickets", "claimed_by"),
    ("automod_logs", "moderator_id"),
    ("automod_rules", "created_by"),
    ("automod_actions", "created_by"),
    ("bot_settings", "updated_by"),
    ("settings_history", "changed_by"),
    ("support_tickets", "archived_by"),
    ("ticket_metrics", "triggered_by"),
    ("faq_entries", "created_by"),
)

# Declared in schema with a user-link column, but not deleted or nulled here.
# user_ai_preferences: opt-out flags must survive erasure so objecting to AI
# review is not reversed. Default-enabled rows (both flags on) are removed
# in a dedicated statement; rows with any opt-out are kept.
RETAINED_USER_LINKS: tuple[tuple[str, str], ...] = (
    ("premium_subs", "user_id"),
    ("user_ai_preferences", "user_id"),
)

# Added after the original purge list. Skipped when table/column is absent.
SCHEMA_OPTIONAL_LINKS: frozenset[tuple[str, str]] = frozenset(
    {
        ("invite_tracker", "user_id"),
        ("engagement_badges", "user_id"),
        ("engagement_og_claims", "user_id"),
        ("engagement_participants", "user_id"),
        ("engagement_weekly_messages", "user_id"),
        ("engagement_weekly_results", "user_id"),
        ("engagement_streaks", "user_id"),
        ("verification_tickets", "user_id"),
        ("engagement_challenges", "winner_id"),
        ("verification_tickets", "resolved_by_user_id"),
        ("support_tickets", "claimed_by"),
        ("automod_logs", "moderator_id"),
        ("automod_rules", "created_by"),
        ("automod_actions", "created_by"),
        ("bot_settings", "updated_by"),
        ("settings_history", "changed_by"),
        ("support_tickets", "archived_by"),
        ("ticket_metrics", "triggered_by"),
        ("faq_entries", "created_by"),
        ("faq_search_logs", "user_id"),
        ("user_ai_preferences", "user_id"),
    }
)


def classified_user_links() -> set[tuple[str, str]]:
    """Return every (table, column) this module classifies for Discord-user data."""
    return set(TABLES_TO_DELETE) | set(NULL_USER_COLUMNS) | set(RETAINED_USER_LINKS)


async def _present_optional_columns(
    conn: asyncpg.pool.PoolConnectionProxy,
) -> set[tuple[str, str]]:
    tables = sorted({table for table, _column in SCHEMA_OPTIONAL_LINKS})
    rows = await conn.fetch(
        """
        SELECT table_name, column_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = ANY($1::text[])
        """,
        tables,
    )
    wanted = SCHEMA_OPTIONAL_LINKS
    present: set[tuple[str, str]] = set()
    for row in rows:
        pair = (str(row["table_name"]), str(row["column_name"]))
        if pair in wanted:
            present.add(pair)
    return present


def _skip_optional(table: str, column: str, present: set[tuple[str, str]]) -> bool:
    pair = (table, column)
    return pair in SCHEMA_OPTIONAL_LINKS and pair not in present


async def purge_railway_user_data(
    pool: asyncpg.Pool,
    user_id: int,
    *,
    log_prefix: str = "GDPR purge",
) -> None:
    """Delete or anonymize Railway rows for ``user_id`` (Discord snowflake).

    Reminders stay as guild schedule rows; ``message`` is cleared and ``created_by``
    is nulled. Custom-command ``response`` text is left intact; only ``created_by``
    is nulled. ``premium_subs`` is not modified. ``user_ai_preferences`` opt-out
    rows (any flag false) are kept so an AI-review objection is not reversed;
    default-enabled rows are removed. The table is skipped when absent.
    """
    async with acquire_safe(pool) as conn:
        async with conn.transaction():
            present = await _present_optional_columns(conn)

            result = await conn.execute(
                """
                DELETE FROM ticket_summaries
                WHERE ticket_id IN (
                    SELECT id FROM support_tickets WHERE user_id = $1
                )
                """,  # noqa: S608
                user_id,
            )
            logger.info("%s: %s from ticket_summaries (user_id=%s)", log_prefix, result, user_id)

            result = await conn.execute(
                """
                UPDATE reminders
                SET created_by = NULL, message = NULL
                WHERE created_by = $1
                """,
                user_id,
            )
            logger.info("%s: anonymized reminders (user_id=%s) %s", log_prefix, user_id, result)

            for table, col in NULL_USER_COLUMNS:
                if table == "reminders":
                    continue
                if _skip_optional(table, col, present):
                    logger.info(
                        "%s: skipped missing %s.%s (user_id=%s)",
                        log_prefix,
                        table,
                        col,
                        user_id,
                    )
                    continue
                result = await conn.execute(
                    f"UPDATE {table} SET {col} = NULL WHERE {col} = $1",  # noqa: S608
                    user_id,
                )
                logger.info(
                    "%s: anonymized %s.%s (user_id=%s) %s",
                    log_prefix,
                    table,
                    col,
                    user_id,
                    result,
                )

            for table, col in TABLES_TO_DELETE:
                if _skip_optional(table, col, present):
                    logger.info(
                        "%s: skipped missing %s.%s (user_id=%s)",
                        log_prefix,
                        table,
                        col,
                        user_id,
                    )
                    continue
                result = await conn.execute(
                    f"DELETE FROM {table} WHERE {col} = $1",  # noqa: S608
                    user_id,
                )
                logger.info("%s: %s from %s (user_id=%s)", log_prefix, result, table, user_id)

            # Keep opt-out rows. Remove only default-enabled records (both flags on).
            if _skip_optional("user_ai_preferences", "user_id", present):
                logger.info(
                    "%s: skipped missing user_ai_preferences.user_id (user_id=%s)",
                    log_prefix,
                    user_id,
                )
            else:
                result = await conn.execute(
                    """
                    DELETE FROM user_ai_preferences
                    WHERE user_id = $1
                      AND verification_ai_enabled
                      AND automod_ai_enabled
                    """,
                    user_id,
                )
                logger.info(
                    "%s: removed default-enabled user_ai_preferences (user_id=%s) %s",
                    log_prefix,
                    user_id,
                    result,
                )


__all__ = [
    "NULL_USER_COLUMNS",
    "RETAINED_USER_LINKS",
    "SCHEMA_OPTIONAL_LINKS",
    "TABLES_TO_DELETE",
    "USER_LINK_COLUMN_NAMES",
    "classified_user_links",
    "purge_railway_user_data",
]
