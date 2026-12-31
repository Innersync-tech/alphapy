"""Per-Discord-user AI review preferences (verification vision + automod AI).

Global by Discord snowflake, not per guild. Default is both features enabled.
The table is applied with the Alembic CLI (migration ``028_user_ai_preferences``);
Railway ``python3 bot.py`` does not create it.

Lookup fail-safe:
- Missing table (migration not applied): treat as default enabled. No opt-out
  row can exist yet, so sending to the AI provider matches current behavior.
- Any other lookup error (pool down, timeout, unexpected exception): treat as
  not allowed. Do not send data to the AI provider for a user who may have
  opted out.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from asyncpg import exceptions as pg_exceptions

from utils.db_helpers import acquire_safe, is_pool_healthy
from utils.logger import logger

FEATURE_VERIFICATION_AI = "verification_ai"
FEATURE_AUTOMOD_AI = "automod_ai"

AiFeature = Literal["verification_ai", "automod_ai"]

TABLE_NAME = "user_ai_preferences"

UNAVAILABLE_MSG = (
    "AI preferences are temporarily unavailable. Please try again later."
)

_FEATURE_COLUMNS: dict[str, str] = {
    FEATURE_VERIFICATION_AI: "verification_ai_enabled",
    FEATURE_AUTOMOD_AI: "automod_ai_enabled",
}


@dataclass(frozen=bool(1))
class AiPrefLookup:
    verification_ai_enabled: bool
    automod_ai_enabled: bool
    table_missing: bool = False
    lookup_error: bool = False

    def allows(self, feature: AiFeature) -> bool:
        """Whether this feature may send data to the AI provider."""
        if self.table_missing:
            return bool(1)
        if self.lookup_error:
            return False
        if feature == FEATURE_VERIFICATION_AI:
            return self.verification_ai_enabled
        if feature == FEATURE_AUTOMOD_AI:
            return self.automod_ai_enabled
        return False

    @property
    def command_available(self) -> bool:
        return not self.table_missing and not self.lookup_error


def _default_enabled() -> AiPrefLookup:
    return AiPrefLookup(
        verification_ai_enabled=bool(1),
        automod_ai_enabled=bool(1),
    )


def _fail_closed() -> AiPrefLookup:
    return AiPrefLookup(
        verification_ai_enabled=False,
        automod_ai_enabled=False,
        lookup_error=bool(1),
    )


def _missing_table() -> AiPrefLookup:
    return AiPrefLookup(
        verification_ai_enabled=bool(1),
        automod_ai_enabled=bool(1),
        table_missing=bool(1),
    )


async def load_ai_preferences(pool, user_id: int) -> AiPrefLookup:
    """Load AI review flags for ``user_id``.

    Missing table → defaults (both enabled). Other errors → fail closed.
    """
    if not is_pool_healthy(pool):
        logger.warning(
            "ai_preferences: pool unavailable; failing closed for user_id=%s",
            user_id,
        )
        return _fail_closed()

    try:
        async with acquire_safe(pool) as conn:
            row = await conn.fetchrow(
                """
                SELECT verification_ai_enabled, automod_ai_enabled
                FROM user_ai_preferences
                WHERE user_id = $1
                """,
                int(user_id),
            )
    except pg_exceptions.UndefinedTableError:
        logger.info(
            "ai_preferences: table missing; using defaults for user_id=%s",
            user_id,
        )
        return _missing_table()
    except Exception as exc:
        logger.error(
            "ai_preferences: lookup failed for user_id=%s: %s",
            user_id,
            exc,
        )
        return _fail_closed()

    if row is None:
        return _default_enabled()
    return AiPrefLookup(
        verification_ai_enabled=bool(row["verification_ai_enabled"]),
        automod_ai_enabled=bool(row["automod_ai_enabled"]),
    )


async def set_ai_preference(
    pool,
    user_id: int,
    feature: AiFeature,
    enabled: bool,
) -> Literal["ok", "missing_table", "error"]:
    """Upsert one feature flag. Returns a status the slash command can show."""
    if feature not in _FEATURE_COLUMNS:
        logger.error("ai_preferences: unknown feature %r", feature)
        return "error"

    current = await load_ai_preferences(pool, user_id)
    if current.table_missing:
        return "missing_table"
    if current.lookup_error:
        return "error"

    verification = current.verification_ai_enabled
    automod = current.automod_ai_enabled
    if feature == FEATURE_VERIFICATION_AI:
        verification = bool(enabled)
    else:
        automod = bool(enabled)

    try:
        async with acquire_safe(pool) as conn:
            await conn.execute(
                """
                INSERT INTO user_ai_preferences (
                    user_id, verification_ai_enabled, automod_ai_enabled
                )
                VALUES ($1, $2, $3)
                ON CONFLICT (user_id) DO UPDATE SET
                    verification_ai_enabled = EXCLUDED.verification_ai_enabled,
                    automod_ai_enabled = EXCLUDED.automod_ai_enabled
                """,
                int(user_id),
                verification,
                automod,
            )
    except pg_exceptions.UndefinedTableError:
        return "missing_table"
    except Exception as exc:
        logger.error(
            "ai_preferences: write failed for user_id=%s feature=%s: %s",
            user_id,
            feature,
            exc,
        )
        return "error"
    return "ok"


__all__ = [
    "FEATURE_AUTOMOD_AI",
    "FEATURE_VERIFICATION_AI",
    "TABLE_NAME",
    "UNAVAILABLE_MSG",
    "AiFeature",
    "AiPrefLookup",
    "load_ai_preferences",
    "set_ai_preference",
]
