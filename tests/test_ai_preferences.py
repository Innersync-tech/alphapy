"""Tests for per-user AI review opt-out (verification vision + automod AI)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
from asyncpg import exceptions as pg_exceptions

from utils.ai_preferences import (
    FEATURE_AUTOMOD_AI,
    FEATURE_VERIFICATION_AI,
    UNAVAILABLE_MSG,
    load_ai_preferences,
    set_ai_preference,
)
from utils.automod_rules import RuleProcessor, RuleType


class _AcquireCtx:
    def __init__(self, conn):
        self._conn = conn

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *_args):
        return None


def _pool_with_conn(conn: AsyncMock | None = None) -> tuple[MagicMock, AsyncMock]:
    if conn is None:
        conn = AsyncMock()
    pool = MagicMock()
    pool.is_closing.return_value = False
    pool.acquire.return_value = _AcquireCtx(conn)
    return pool, conn


def _undefined_table() -> Exception:
    try:
        return pg_exceptions.UndefinedTableError()
    except TypeError:
        err = pg_exceptions.UndefinedTableError.__new__(pg_exceptions.UndefinedTableError)
        return err


@pytest.mark.asyncio
async def test_load_defaults_when_no_row() -> None:
    pool, conn = _pool_with_conn()
    conn.fetchrow = AsyncMock(return_value=None)
    lookup = await load_ai_preferences(pool, 42)
    assert lookup.verification_ai_enabled is bool(1)
    assert lookup.automod_ai_enabled is bool(1)
    assert lookup.table_missing is False
    assert lookup.lookup_error is False
    assert lookup.allows(FEATURE_VERIFICATION_AI) is bool(1)
    assert lookup.allows(FEATURE_AUTOMOD_AI) is bool(1)


@pytest.mark.asyncio
async def test_load_persisted_flags() -> None:
    pool, conn = _pool_with_conn()
    conn.fetchrow = AsyncMock(
        return_value={
            "verification_ai_enabled": False,
            "automod_ai_enabled": bool(1),
        }
    )
    lookup = await load_ai_preferences(pool, 7)
    assert lookup.verification_ai_enabled is False
    assert lookup.automod_ai_enabled is bool(1)
    assert lookup.allows(FEATURE_VERIFICATION_AI) is False
    assert lookup.allows(FEATURE_AUTOMOD_AI) is bool(1)


@pytest.mark.asyncio
async def test_missing_table_returns_default_enabled() -> None:
    pool, conn = _pool_with_conn()
    conn.fetchrow = AsyncMock(side_effect=_undefined_table())
    lookup = await load_ai_preferences(pool, 1)
    assert lookup.table_missing is bool(1)
    assert lookup.allows(FEATURE_VERIFICATION_AI) is bool(1)
    assert lookup.allows(FEATURE_AUTOMOD_AI) is bool(1)
    assert lookup.command_available is False


@pytest.mark.asyncio
async def test_lookup_error_fails_closed() -> None:
    pool, conn = _pool_with_conn()
    conn.fetchrow = AsyncMock(side_effect=RuntimeError("connection timed out"))
    lookup = await load_ai_preferences(pool, 1)
    assert lookup.lookup_error is bool(1)
    assert lookup.allows(FEATURE_VERIFICATION_AI) is False
    assert lookup.allows(FEATURE_AUTOMOD_AI) is False
    assert lookup.command_available is False


@pytest.mark.asyncio
async def test_unhealthy_pool_fails_closed() -> None:
    lookup = await load_ai_preferences(None, 1)
    assert lookup.lookup_error is bool(1)
    assert lookup.allows(FEATURE_VERIFICATION_AI) is False


@pytest.mark.asyncio
async def test_set_upserts_toggled_flag() -> None:
    pool, conn = _pool_with_conn()
    conn.fetchrow = AsyncMock(return_value=None)
    conn.execute = AsyncMock(return_value="INSERT 1")
    status = await set_ai_preference(pool, 42, FEATURE_VERIFICATION_AI, False)
    assert status == "ok"
    sql = conn.execute.await_args.args[0]
    assert "INSERT INTO user_ai_preferences" in sql
    assert conn.execute.await_args.args[1:] == (42, False, bool(1))


@pytest.mark.asyncio
async def test_set_returns_missing_table() -> None:
    pool, conn = _pool_with_conn()
    conn.fetchrow = AsyncMock(side_effect=_undefined_table())
    status = await set_ai_preference(pool, 42, FEATURE_AUTOMOD_AI, False)
    assert status == "missing_table"


@pytest.mark.asyncio
async def test_command_unavailable_when_table_missing() -> None:
    from cogs.ai_preferences import AiPreferencesCog

    bot = MagicMock()
    bot.add_view = MagicMock()
    cog = AiPreferencesCog(bot)
    interaction = MagicMock()
    interaction.user.id = 99
    interaction.response.send_message = AsyncMock()

    with (
        patch(
            "cogs.ai_preferences.get_bot_db_pool",
            return_value=MagicMock(),
        ),
        patch(
            "cogs.ai_preferences.load_ai_preferences",
            new=AsyncMock(
                return_value=SimpleNamespace(
                    command_available=False,
                    table_missing=bool(1),
                    lookup_error=False,
                )
            ),
        ),
    ):
        await cog.ai_preferences.callback(cog, interaction)

    interaction.response.send_message.assert_awaited_once()
    kwargs = interaction.response.send_message.await_args.kwargs
    args = interaction.response.send_message.await_args.args
    assert UNAVAILABLE_MSG in (args[0] if args else kwargs.get("content", ""))
    assert kwargs.get("ephemeral") is bool(1)


@pytest.mark.asyncio
async def test_command_shows_buttons_when_table_ok() -> None:
    from cogs.ai_preferences import AiPreferencesCog, AiPreferencesView
    from utils.ai_preferences import AiPrefLookup

    bot = MagicMock()
    bot.add_view = MagicMock()
    cog = AiPreferencesCog(bot)
    interaction = MagicMock()
    interaction.user.id = 99
    interaction.response.send_message = AsyncMock()
    lookup = AiPrefLookup(verification_ai_enabled=bool(1), automod_ai_enabled=False)

    with (
        patch("cogs.ai_preferences.get_bot_db_pool", return_value=MagicMock()),
        patch("cogs.ai_preferences.load_ai_preferences", new=AsyncMock(return_value=lookup)),
    ):
        await cog.ai_preferences.callback(cog, interaction)

    kwargs = interaction.response.send_message.await_args.kwargs
    assert kwargs["ephemeral"] is bool(1)
    assert isinstance(kwargs["view"], AiPreferencesView)
    labels = [
        child.label
        for child in kwargs["view"].children
        if getattr(child, "label", None)
    ]
    assert "Verification AI: On" in labels
    assert "Auto-mod AI: Off" in labels


class _AiDummyMessage:
    def __init__(self, content: str, user_id: int = 11):
        self.content = content
        self.mentions: list[Any] = []
        self.author = SimpleNamespace(id=user_id)
        self.guild = SimpleNamespace(id=22)


@pytest.mark.asyncio
async def test_automod_skips_ai_but_rule_based_still_fires() -> None:
    from utils.ai_preferences import AiPrefLookup

    processor = RuleProcessor(bot=None)
    opted_out = AiPrefLookup(
        verification_ai_enabled=bool(1),
        automod_ai_enabled=False,
    )
    ask = AsyncMock(return_value='{"violates": 1}')

    msg = cast(discord.Message, _AiDummyMessage("please try this"))
    with (
        patch("utils.ai_preferences.load_ai_preferences", new=AsyncMock(return_value=opted_out)),
        patch("gpt.helpers.ask_gpt", new=ask),
    ):
        ai_rule = {
            "id": 1,
            "rule_type": RuleType.AI.value,
            "config": {"policy": "test", "threshold": 0.1},
        }
        ai_result = await processor.evaluate_rule(ai_rule, msg, {})
        content_rule = {
            "id": 2,
            "rule_type": RuleType.CONTENT.value,
            "config": {"content_type": "bad_words", "words": "try"},
        }
        content_result = await processor.evaluate_rule(content_rule, msg, {})

    assert ai_result.triggered is False
    assert "skipped" in ai_result.reason.lower()
    assert content_result.triggered is bool(1)
    ask.assert_not_awaited()


@pytest.mark.asyncio
async def test_automod_lookup_error_skips_ai_without_provider_call() -> None:
    from utils.ai_preferences import AiPrefLookup

    processor = RuleProcessor(bot=None)
    fail_closed = AiPrefLookup(
        verification_ai_enabled=False,
        automod_ai_enabled=False,
        lookup_error=bool(1),
    )
    ask = AsyncMock(return_value="should not be called")
    msg = cast(discord.Message, _AiDummyMessage("hello"))
    with (
        patch(
            "utils.ai_preferences.load_ai_preferences",
            new=AsyncMock(return_value=fail_closed),
        ),
        patch("gpt.helpers.ask_gpt", new=ask),
    ):
        result = await processor.evaluate_rule(
            {"id": 1, "rule_type": RuleType.AI.value, "config": {}},
            msg,
            {},
        )
    assert result.triggered is False
    ask.assert_not_awaited()


def _verification_cog() -> Any:
    from cogs.verification import VerificationCog

    bot = MagicMock()
    bot.settings.get = MagicMock(return_value=bool(1))
    bot.loop.create_task = MagicMock()
    bot.add_view = MagicMock()
    cog = VerificationCog(bot)
    cog.db = MagicMock()
    cog.db.is_closing.return_value = False
    cog._get_category_id = MagicMock(return_value=99)
    cog._get_reviewer_role_id = MagicMock(return_value=777)
    cog._update_verification_ticket = AsyncMock()
    cog.send_log_embed = AsyncMock()
    return cog


def _verification_message(*, user_id: int = 42) -> MagicMock:
    message = MagicMock()
    message.author.bot = False
    message.author.id = user_id
    message.author.mention = f"<@{user_id}>"
    message.author.display_name = "Tester"
    message.author.name = "tester"
    message.guild.id = 1
    message.guild.get_member = MagicMock(return_value=None)
    attachment = MagicMock()
    attachment.content_type = "image/png"
    attachment.url = "https://cdn.example/proof.png"
    message.attachments = [attachment]
    message.channel = MagicMock(spec=discord.TextChannel)
    message.channel.id = 555
    message.channel.mention = "#verify-tester"
    message.channel.category = SimpleNamespace(id=99)
    message.channel.send = AsyncMock()
    return message


@pytest.mark.asyncio
async def test_verification_opt_out_skips_vision_and_posts_manual_review() -> None:
    from cogs.verification import (
        VERIFICATION_AI_OPT_OUT_MEMBER,
        VERIFICATION_AI_OPT_OUT_STAFF,
        ManualReviewView,
    )
    from utils.ai_preferences import AiPrefLookup

    cog = _verification_cog()
    message = _verification_message()
    vision = AsyncMock(return_value='{"can_verify": 1}')
    opted_out = AiPrefLookup(
        verification_ai_enabled=False,
        automod_ai_enabled=bool(1),
    )

    with (
        patch("cogs.verification.is_module_enabled_async", new=AsyncMock(return_value=bool(1))),
        patch("cogs.verification.load_ai_preferences", new=AsyncMock(return_value=opted_out)),
        patch("cogs.verification.ask_gpt_vision", new=vision),
    ):
        await cog.on_message(message)

    vision.assert_not_awaited()
    cog._update_verification_ticket.assert_awaited_once()
    ticket_kwargs = cog._update_verification_ticket.await_args.kwargs
    assert ticket_kwargs["status"] == "manual_review"
    assert ticket_kwargs["ai_needs_manual_review"] is bool(1)
    assert "opted out" in ticket_kwargs["ai_reason"].lower()

    message.channel.send.assert_awaited()
    send_kwargs = message.channel.send.await_args.kwargs
    assert send_kwargs["content"] == "<@&777>"
    assert isinstance(send_kwargs["view"], ManualReviewView)
    assert VERIFICATION_AI_OPT_OUT_MEMBER in send_kwargs["embed"].description

    log_kwargs = cog.send_log_embed.await_args.kwargs
    assert VERIFICATION_AI_OPT_OUT_STAFF in log_kwargs["description"]


@pytest.mark.asyncio
async def test_verification_lookup_error_skips_vision() -> None:
    from utils.ai_preferences import AiPrefLookup

    cog = _verification_cog()
    message = _verification_message()
    vision = AsyncMock(return_value="nope")
    fail_closed = AiPrefLookup(
        verification_ai_enabled=False,
        automod_ai_enabled=False,
        lookup_error=bool(1),
    )

    with (
        patch("cogs.verification.is_module_enabled_async", new=AsyncMock(return_value=bool(1))),
        patch("cogs.verification.load_ai_preferences", new=AsyncMock(return_value=fail_closed)),
        patch("cogs.verification.ask_gpt_vision", new=vision),
    ):
        await cog.on_message(message)

    vision.assert_not_awaited()
    cog._update_verification_ticket.assert_awaited_once()


@pytest.mark.asyncio
async def test_toggle_button_persists_and_refreshes() -> None:
    from cogs.ai_preferences import AiPreferencesView
    from utils.ai_preferences import AiPrefLookup

    view = AiPreferencesView(verification_enabled=bool(1), automod_enabled=bool(1))
    interaction = MagicMock()
    interaction.user.id = 5
    interaction.response.send_message = AsyncMock()
    interaction.response.edit_message = AsyncMock()

    after = AiPrefLookup(verification_ai_enabled=False, automod_ai_enabled=bool(1))
    with (
        patch("cogs.ai_preferences.get_bot_db_pool", return_value=MagicMock()),
        patch(
            "cogs.ai_preferences.load_ai_preferences",
            new=AsyncMock(
                side_effect=[
                    AiPrefLookup(bool(1), bool(1)),
                    after,
                ]
            ),
        ),
        patch(
            "cogs.ai_preferences.set_ai_preference",
            new=AsyncMock(return_value="ok"),
        ) as setter,
    ):
        await view.toggle_verification.callback(interaction)

    setter.assert_awaited_once()
    assert setter.await_args.args[2] == FEATURE_VERIFICATION_AI
    assert setter.await_args.args[3] is False
    interaction.response.edit_message.assert_awaited_once()
    labels = [
        child.label
        for child in view.children
        if getattr(child, "label", None)
    ]
    assert "Verification AI: Off" in labels
