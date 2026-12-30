"""Run purge SQL against a throwaway local Postgres built from Alembic.

Skipped when ``ALPHAPY_PURGE_TEST_DSN`` (default ``postgresql:///alphapy_purge_test``)
is unreachable. Does not touch production.
"""

from __future__ import annotations

import os
from datetime import date

import pytest

PURGE_TEST_DSN = os.environ.get(
    "ALPHAPY_PURGE_TEST_DSN", "postgresql:///alphapy_purge_test"
)
USER_A = 910000000000000001
USER_B = 910000000000000002
GUILD = 1


async def _connect_or_skip():
    import asyncpg

    try:
        return await asyncpg.create_pool(PURGE_TEST_DSN, min_size=1, max_size=2)
    except Exception as exc:
        pytest.skip(f"local purge test database not available: {exc}")


@pytest.mark.asyncio
async def test_purge_railway_against_alembic_schema() -> None:
    from utils.gdpr_railway_purge import purge_railway_user_data

    pool = await _connect_or_skip()
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS ticket_summaries (
                    id SERIAL PRIMARY KEY,
                    ticket_id INTEGER NOT NULL,
                    summary TEXT NOT NULL,
                    similarity_key TEXT,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                )
                """
            )
            await conn.execute("DROP TABLE IF EXISTS invite_tracker")
            await conn.execute("DROP TABLE IF EXISTS verification_tickets")
            await conn.execute("DROP TABLE IF EXISTS ticket_metrics")
            await conn.execute(
                """
                TRUNCATE TABLE
                    ticket_summaries,
                    support_tickets,
                    alphapy_discord_links,
                    onboarding,
                    reminders,
                    custom_commands,
                    audit_logs,
                    terms_acceptance,
                    gdpr_acceptance,
                    gpt_usage,
                    agent_session_usage,
                    automod_logs,
                    automod_user_history,
                    automod_rules,
                    automod_actions,
                    app_reflections,
                    growth_checkins,
                    agent_nudge_state,
                    engagement_weekly_results,
                    engagement_weekly_awards,
                    engagement_weekly_messages,
                    engagement_participants,
                    engagement_challenges,
                    engagement_badges,
                    engagement_og_claims,
                    engagement_streaks,
                    bot_settings,
                    settings_history,
                    premium_subs,
                    faq_search_logs
                RESTART IDENTITY CASCADE
                """
            )
            await _seed_alembic_rows(conn)

        await purge_railway_user_data(pool, USER_A, log_prefix="postgres_purge_test")

        async with pool.acquire() as conn:
            await _assert_alembic_purge(conn)
            await _assert_runtime_tables_optional_then_present(conn, pool)
    finally:
        await pool.close()


async def _seed_alembic_rows(conn) -> None:
    await conn.execute(
        "INSERT INTO alphapy_discord_links (innersync_user_id, discord_user_id) "
        "VALUES ('aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee', $1)",
        USER_A,
    )
    await conn.execute(
        "INSERT INTO onboarding (guild_id, user_id, responses) VALUES ($1, $2, '{}'::jsonb), ($1, $3, '{}'::jsonb)",
        GUILD,
        USER_A,
        USER_B,
    )
    ticket_a = await conn.fetchval(
        "INSERT INTO support_tickets (guild_id, user_id, description) VALUES ($1, $2, 'own') RETURNING id",
        GUILD,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO support_tickets (guild_id, user_id, description, claimed_by) "
        "VALUES ($1, $2, 'other', $3)",
        GUILD,
        USER_B,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO ticket_summaries (ticket_id, summary) VALUES ($1, 'summary')",
        ticket_a,
    )
    await conn.execute(
        "INSERT INTO reminders (guild_id, name, channel_id, message, created_by) "
        "VALUES ($1, 'event', 10, 'secret body', $2)",
        GUILD,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO custom_commands "
        "(guild_id, name, trigger_type, trigger_value, response, created_by) "
        "VALUES ($1, 'ping', 'exact', 'ping', 'pong stays', $2)",
        GUILD,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO audit_logs (guild_id, user_id, command_name, command_type) "
        "VALUES ($1, $2, 'help', 'slash')",
        GUILD,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO terms_acceptance (user_id, version) VALUES ($1, 'test')",
        USER_A,
    )
    await conn.execute(
        "INSERT INTO gdpr_acceptance (user_id, accepted, guild_id) VALUES ($1, 1, $2)",
        USER_A,
        GUILD,
    )
    await conn.execute(
        "INSERT INTO gpt_usage (user_id, guild_id, usage_date, call_count) "
        "VALUES ($1, $2, CURRENT_DATE, 3)",
        USER_A,
        GUILD,
    )
    await conn.execute(
        "INSERT INTO agent_session_usage (user_id, usage_date, session_count) "
        "VALUES ($1, CURRENT_DATE, 2)",
        USER_A,
    )
    action_id = await conn.fetchval(
        "INSERT INTO automod_actions (guild_id, action_type, config, created_by) "
        "VALUES ($1, 'warn', '{}'::jsonb, $2) RETURNING id",
        GUILD,
        USER_A,
    )
    rule_id = await conn.fetchval(
        "INSERT INTO automod_rules (guild_id, rule_type, name, config, action_id, created_by) "
        "VALUES ($1, 'spam', 'test', '{}'::jsonb, $2, $3) RETURNING id",
        GUILD,
        action_id,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO automod_logs (guild_id, user_id, rule_id, action_taken, moderator_id) "
        "VALUES ($1, $2, $3, 'warn', $4)",
        GUILD,
        USER_B,
        rule_id,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO automod_user_history (guild_id, user_id, rule_type) VALUES ($1, $2, 'spam')",
        GUILD,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO app_reflections (user_id, reflection_id, plaintext_content) "
        "VALUES ($1, 'r1', '{}'::jsonb)",
        USER_A,
    )
    await conn.execute(
        "INSERT INTO growth_checkins (guild_id, user_id) VALUES ($1, $2)",
        GUILD,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO agent_nudge_state (innersync_user_id, discord_user_id) "
        "VALUES ('aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee', $1)",
        USER_A,
    )
    await conn.execute(
        "INSERT INTO engagement_badges (guild_id, user_id, badge_key) VALUES ($1, $2, 'og')",
        GUILD,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO engagement_og_claims (guild_id, user_id) VALUES ($1, $2)",
        GUILD,
        USER_A,
    )
    challenge_id = await conn.fetchval(
        "INSERT INTO engagement_challenges (guild_id, mode, winner_id) "
        "VALUES ($1, 'leaderboard', $2) RETURNING id",
        GUILD,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO engagement_participants (challenge_id, user_id, message_count) "
        "VALUES ($1, $2, 4)",
        challenge_id,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO engagement_weekly_messages "
        "(guild_id, message_id, channel_id, user_id, created_at) "
        "VALUES ($1, 99, 10, $2, NOW())",
        GUILD,
        USER_A,
    )
    week_id = await conn.fetchval(
        "INSERT INTO engagement_weekly_awards (guild_id, week_start, week_end) "
        "VALUES ($1, $2, $3) RETURNING id",
        GUILD,
        date(2026, 1, 1),
        date(2026, 1, 7),
    )
    await conn.execute(
        "INSERT INTO engagement_weekly_results (week_id, award_key, user_id, metric) "
        "VALUES ($1, 'star', $2, 1)",
        week_id,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO engagement_streaks (guild_id, user_id, current_days) VALUES ($1, $2, 3)",
        GUILD,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO bot_settings (guild_id, scope, key, value, updated_by) "
        "VALUES ($1, 'system', 'log_channel_id', '1'::jsonb, $2)",
        GUILD,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO settings_history "
        "(guild_id, scope, key, new_value, changed_by, change_type) "
        "VALUES ($1, 'system', 'log_channel_id', '1'::jsonb, $2, 'update')",
        GUILD,
        USER_A,
    )
    await conn.execute(
        "INSERT INTO premium_subs (user_id, guild_id, tier, status) "
        "VALUES ($1, $2, 'monthly', 'active')",
        USER_A,
        GUILD,
    )
    await conn.execute(
        "INSERT INTO faq_search_logs (user_id, query, results_count) VALUES ($1, 'q', 1)",
        USER_A,
    )


async def _assert_alembic_purge(conn) -> None:
    assert await conn.fetchval(
        "SELECT COUNT(*) FROM alphapy_discord_links WHERE discord_user_id = $1", USER_A
    ) == 0
    assert await conn.fetchval(
        "SELECT COUNT(*) FROM onboarding WHERE user_id = $1", USER_A
    ) == 0
    assert await conn.fetchval(
        "SELECT COUNT(*) FROM onboarding WHERE user_id = $1", USER_B
    ) == 1
    assert await conn.fetchval(
        "SELECT COUNT(*) FROM support_tickets WHERE user_id = $1", USER_A
    ) == 0
    claimed = await conn.fetchval(
        "SELECT claimed_by FROM support_tickets WHERE user_id = $1", USER_B
    )
    assert claimed is None
    assert await conn.fetchval("SELECT COUNT(*) FROM ticket_summaries") == 0
    reminder = await conn.fetchrow(
        "SELECT created_by, message FROM reminders WHERE name = 'event'"
    )
    assert reminder["created_by"] is None
    assert reminder["message"] is None
    command = await conn.fetchrow(
        "SELECT created_by, response FROM custom_commands WHERE name = 'ping'"
    )
    assert command["created_by"] is None
    assert command["response"] == "pong stays"
    assert await conn.fetchval(
        "SELECT COUNT(*) FROM engagement_badges WHERE user_id = $1", USER_A
    ) == 0
    assert await conn.fetchval(
        "SELECT winner_id FROM engagement_challenges LIMIT 1"
    ) is None
    assert await conn.fetchval(
        "SELECT updated_by FROM bot_settings WHERE guild_id = $1", GUILD
    ) is None
    assert await conn.fetchval(
        "SELECT COUNT(*) FROM premium_subs WHERE user_id = $1", USER_A
    ) == 1
    assert await conn.fetchval(
        "SELECT COUNT(*) FROM faq_search_logs WHERE user_id = $1", USER_A
    ) == 0
    assert await conn.fetchval(
        "SELECT to_regclass('public.invite_tracker')"
    ) is None
    assert await conn.fetchval(
        "SELECT to_regclass('public.verification_tickets')"
    ) is None


async def _assert_runtime_tables_optional_then_present(conn, pool) -> None:
    from utils.gdpr_railway_purge import purge_railway_user_data

    await conn.execute(
        """
        CREATE TABLE invite_tracker (
            guild_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            invite_count INTEGER DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    await conn.execute(
        "INSERT INTO invite_tracker (guild_id, user_id, invite_count) VALUES ($1, $2, 4)",
        GUILD,
        USER_A,
    )
    await conn.execute(
        """
        CREATE TABLE verification_tickets (
            id SERIAL PRIMARY KEY,
            guild_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            channel_id BIGINT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
        )
        """
    )
    await conn.execute(
        "INSERT INTO verification_tickets (guild_id, user_id, channel_id) VALUES ($1, $2, 20)",
        GUILD,
        USER_A,
    )
    await purge_railway_user_data(pool, USER_A, log_prefix="postgres_purge_test")
    assert await conn.fetchval(
        "SELECT COUNT(*) FROM invite_tracker WHERE user_id = $1", USER_A
    ) == 0
    assert await conn.fetchval(
        "SELECT COUNT(*) FROM verification_tickets WHERE user_id = $1", USER_A
    ) == 0

    await conn.execute(
        "ALTER TABLE support_tickets ADD COLUMN IF NOT EXISTS archived_by BIGINT"
    )
    await conn.execute(
        "UPDATE support_tickets SET archived_by = $1 WHERE user_id = $2",
        USER_A,
        USER_B,
    )
    await conn.execute(
        """
        CREATE TABLE ticket_metrics (
            id BIGSERIAL PRIMARY KEY,
            snapshot JSONB,
            scope TEXT,
            counts JSONB,
            average_cycle_time BIGINT,
            triggered_by BIGINT,
            created_at TIMESTAMPTZ DEFAULT NOW()
        )
        """
    )
    await conn.execute(
        "INSERT INTO ticket_metrics (snapshot, scope, counts, triggered_by) "
        "VALUES ('{}'::jsonb, '7d', '{}'::jsonb, $1)",
        USER_A,
    )
    await conn.execute(
        "ALTER TABLE faq_entries ADD COLUMN IF NOT EXISTS created_by BIGINT"
    )
    await conn.execute(
        "INSERT INTO faq_entries (summary, created_by) VALUES ('keep text', $1)",
        USER_A,
    )
    await conn.execute(
        "ALTER TABLE verification_tickets ADD COLUMN resolved_by_user_id BIGINT"
    )
    await conn.execute(
        "INSERT INTO verification_tickets (guild_id, user_id, channel_id, resolved_by_user_id) "
        "VALUES ($1, $2, 21, $3)",
        GUILD,
        USER_B,
        USER_A,
    )
    await purge_railway_user_data(pool, USER_A, log_prefix="postgres_purge_test")
    row = await conn.fetchrow(
        "SELECT user_id, resolved_by_user_id FROM verification_tickets WHERE user_id = $1",
        USER_B,
    )
    assert row["user_id"] == USER_B
    assert row["resolved_by_user_id"] is None
    assert await conn.fetchval(
        "SELECT archived_by FROM support_tickets WHERE user_id = $1", USER_B
    ) is None
    assert await conn.fetchval(
        "SELECT triggered_by FROM ticket_metrics LIMIT 1"
    ) is None
    faq = await conn.fetchrow("SELECT summary, created_by FROM faq_entries LIMIT 1")
    assert faq["summary"] == "keep text"
    assert faq["created_by"] is None
