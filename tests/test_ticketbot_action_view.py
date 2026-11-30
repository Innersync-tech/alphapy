"""TicketActionView persistence, post-restart ticket_id resolution, and early ACK."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import discord
import pytest
from discord.ui.view import ViewStore

from cogs.ticketbot import (
    IdleTicketView,
    TicketActionView,
    TicketBot,
    TicketOpenView,
    idle_dm_description,
    lookup_ticket_id_and_guild_for_user,
    lookup_ticket_id_by_channel,
)

EXPECTED_ACTION_CUSTOM_IDS = {
    "ticket_claim_btn",
    "ticket_close_btn",
    "ticket_wait_btn",
    "ticket_escalate_btn",
    "ticket_archive_btn",
    "ticket_suggest_btn",
}


class _AcquireCtx:
    def __init__(self, conn):
        self._conn = conn

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, *_args):
        return None


def _bot() -> MagicMock:
    bot = MagicMock()
    bot.settings.get = MagicMock(return_value=True)
    return bot


def _cog_with_db(conn: AsyncMock | None = None) -> MagicMock:
    cog = MagicMock()
    cog.db = MagicMock()
    cog.db.is_closing.return_value = False
    if conn is not None:
        cog.db.acquire.return_value = _AcquireCtx(conn)
    return cog


def _store_lookup(store: ViewStore, custom_id: str, message_id: int | None = None):
    """Mirror discord.py 2.7 ViewStore.dispatch_view key order (message_id, then None)."""
    key = (discord.ComponentType.button.value, custom_id)
    item = None
    if message_id is not None:
        item = store._views.get(message_id, {}).get(key)
    if item is None:
        item = store._views.get(None, {}).get(key)
    return item


def _staff_interaction(*, channel_id: int = 888, guild_id: int = 11) -> MagicMock:
    interaction = MagicMock()
    interaction.user.id = 42
    interaction.user.mention = "<@42>"
    interaction.guild = MagicMock()
    interaction.guild.id = guild_id
    interaction.channel = MagicMock()
    interaction.channel.id = channel_id
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.response.defer = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    interaction.edit_original_response = AsyncMock()
    return interaction


def test_ticketbot_registers_persistent_ticket_views() -> None:
    bot = _bot()
    TicketBot(bot)

    registered = [call.args[0] for call in bot.add_view.call_args_list]
    assert any(isinstance(view, TicketOpenView) for view in registered)

    action_views = [view for view in registered if isinstance(view, TicketActionView)]
    assert len(action_views) == 1
    persistent = action_views[0]
    assert persistent.timeout is None
    assert persistent.ticket_id == 0
    assert {child.custom_id for child in persistent.children} == EXPECTED_ACTION_CUSTOM_IDS

    idle_views = [view for view in registered if isinstance(view, IdleTicketView)]
    assert len(idle_views) == 1
    idle = idle_views[0]
    assert idle.timeout is None
    assert idle.ticket_id == 0
    assert idle.guild_id == 0
    assert {child.custom_id for child in idle.children} == {"idle_close", "idle_keep"}


def test_action_view_keeps_existing_static_custom_ids() -> None:
    view = TicketActionView(_bot(), ticket_id=12, timeout=None)
    assert view.is_persistent()
    assert {child.custom_id for child in view.children} == EXPECTED_ACTION_CUSTOM_IDS


def test_viewstore_dispatch_after_simulated_restart_uses_persistent_view() -> None:
    """After restart only add_view(view) remains; clicks on old messages fall back to it."""
    store = ViewStore(MagicMock())
    persistent = TicketActionView(_bot(), ticket_id=0, timeout=None)
    store.add_view(persistent)

    live = TicketActionView(_bot(), ticket_id=42, timeout=None)
    store.add_view(live, message_id=999)

    same_process = _store_lookup(store, "ticket_claim_btn", message_id=999)
    assert same_process is not None
    assert same_process.view is live
    assert same_process.view.ticket_id == 42

    after_restart = _store_lookup(store, "ticket_close_btn", message_id=555)
    assert after_restart is not None
    assert after_restart.view is persistent
    assert after_restart.view.ticket_id == 0

    overwritten = TicketActionView(_bot(), ticket_id=99, timeout=None)
    store.add_view(overwritten)
    fallback = _store_lookup(store, "ticket_wait_btn", message_id=555)
    assert fallback is not None
    assert fallback.view is overwritten
    assert fallback.view.ticket_id == 99


def test_claimed_copy_does_not_mutate_persistent_template() -> None:
    persistent = TicketActionView(_bot(), ticket_id=0, timeout=None)
    claimed = persistent.with_claimed_buttons(77)
    closed = persistent.with_closed_buttons(77)

    claim_btn = next(c for c in persistent.children if c.custom_id == "ticket_claim_btn")
    archive_btn = next(c for c in persistent.children if c.custom_id == "ticket_archive_btn")
    assert claim_btn.disabled is False
    assert claim_btn.label == "🎟️ Claim ticket"
    assert archive_btn.disabled is True

    claimed_btn = next(c for c in claimed.children if c.custom_id == "ticket_claim_btn")
    assert claimed.ticket_id == 77
    assert claimed_btn.disabled is True
    assert claimed_btn.label == "Claimed"

    closed_archive = next(c for c in closed.children if c.custom_id == "ticket_archive_btn")
    closed_close = next(c for c in closed.children if c.custom_id == "ticket_close_btn")
    assert closed.ticket_id == 77
    assert closed_close.disabled is True
    assert closed_archive.disabled is False


@pytest.mark.asyncio
async def test_resolve_ticket_id_keeps_in_process_id_without_db() -> None:
    view = TicketActionView(_bot(), ticket_id=42, cog=_cog_with_db(), timeout=None)
    interaction = _staff_interaction(channel_id=1, guild_id=2)
    with patch("cogs.ticketbot.lookup_ticket_id_by_channel", new=AsyncMock(return_value=99)) as lookup:
        assert await view.resolve_ticket_id(interaction) == 42
    lookup.assert_not_awaited()
    assert view.ticket_id == 42


@pytest.mark.asyncio
async def test_resolve_ticket_id_after_restart_uses_channel_and_does_not_cache() -> None:
    cog = _cog_with_db()
    view = TicketActionView(_bot(), ticket_id=0, cog=cog, timeout=None)
    interaction = _staff_interaction(channel_id=888, guild_id=11)
    with patch("cogs.ticketbot.lookup_ticket_id_by_channel", new=AsyncMock(return_value=77)) as lookup:
        assert await view.resolve_ticket_id(interaction) == 77
        assert await view.resolve_ticket_id(interaction) == 77
    assert lookup.await_count == 2
    lookup.assert_awaited_with(cog.db, 888, 11)
    assert view.ticket_id == 0


@pytest.mark.asyncio
async def test_lookup_ticket_id_by_channel_queries_support_tickets() -> None:
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": 77})
    pool = MagicMock()
    with (
        patch("cogs.ticketbot.is_pool_healthy", return_value=True),
        patch("cogs.ticketbot.acquire_safe", side_effect=lambda _pool: _AcquireCtx(conn)),
    ):
        assert await lookup_ticket_id_by_channel(pool, 888, 11) == 77
    sql = conn.fetchrow.await_args.args[0]
    assert "support_tickets" in sql
    assert "channel_id" in sql
    assert conn.fetchrow.await_args.args[1:] == (888, 11)


@pytest.mark.asyncio
async def test_claim_after_restart_updates_channel_ticket_and_acks_first() -> None:
    conn = AsyncMock()
    cog = _cog_with_db(conn)
    view = TicketActionView(_bot(), ticket_id=0, cog=cog, timeout=None)
    interaction = _staff_interaction()
    order: list[str] = []
    db_rows = [{"id": 77}, {"id": 77}]

    async def _defer(**_kwargs):
        order.append("defer")

    async def _fetchrow(*_args, **_kwargs):
        order.append("db")
        return db_rows[len([step for step in order if step == "db"]) - 1]

    interaction.response.defer = AsyncMock(side_effect=_defer)
    conn.fetchrow = AsyncMock(side_effect=_fetchrow)

    with (
        patch("cogs.ticketbot.validate_admin", new=AsyncMock(return_value=(True, None))),
        patch("cogs.ticketbot.is_pool_healthy", return_value=True),
        patch("cogs.ticketbot.acquire_safe", side_effect=lambda _pool: _AcquireCtx(conn)),
        patch.object(TicketActionView, "_log", new=AsyncMock()),
    ):
        button = next(child for child in view.children if child.custom_id == "ticket_claim_btn")
        await button.callback(interaction)

    assert order[0] == "defer"
    assert "db" in order
    assert order.index("defer") < order.index("db")
    update_sql = conn.fetchrow.await_args_list[-1].args[0]
    assert "UPDATE support_tickets" in update_sql
    assert conn.fetchrow.await_args_list[-1].args[-1] == 77
    interaction.edit_original_response.assert_awaited()
    edited_view = interaction.edit_original_response.await_args.kwargs["view"]
    assert edited_view.ticket_id == 77
    persist_claim = next(c for c in view.children if c.custom_id == "ticket_claim_btn")
    assert persist_claim.disabled is False
    assert persist_claim.label == "🎟️ Claim ticket"


@pytest.mark.asyncio
async def test_claim_in_process_uses_instance_ticket_id() -> None:
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": 42})
    cog = _cog_with_db(conn)
    view = TicketActionView(_bot(), ticket_id=42, cog=cog, timeout=None)
    interaction = _staff_interaction()

    with (
        patch("cogs.ticketbot.validate_admin", new=AsyncMock(return_value=(True, None))),
        patch("cogs.ticketbot.is_pool_healthy", return_value=True),
        patch("cogs.ticketbot.acquire_safe", side_effect=lambda _pool: _AcquireCtx(conn)),
        patch("cogs.ticketbot.lookup_ticket_id_by_channel", new=AsyncMock(return_value=99)) as lookup,
        patch.object(TicketActionView, "_log", new=AsyncMock()),
    ):
        button = next(child for child in view.children if child.custom_id == "ticket_claim_btn")
        await button.callback(interaction)

    lookup.assert_not_awaited()
    assert conn.fetchrow.await_count == 1
    assert conn.fetchrow.await_args.args[-1] == 42


@pytest.mark.asyncio
async def test_close_defers_before_channel_edit_and_uses_resolved_id() -> None:
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(side_effect=[{"id": 77}, {"id": 77, "user_id": 5, "channel_id": 888}])
    cog = _cog_with_db(conn)
    view = TicketActionView(_bot(), ticket_id=0, cog=cog, timeout=None)
    interaction = _staff_interaction()
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 888
    channel.overwrites = {}
    channel.guild = MagicMock()
    channel.guild.default_role = MagicMock()
    channel.guild.get_member = MagicMock(return_value=None)
    order: list[str] = []

    async def _defer(**_kwargs):
        order.append("defer")

    async def _edit(*_args, **_kwargs):
        order.append("channel_edit")

    channel.edit = AsyncMock(side_effect=_edit)
    interaction.channel = channel
    interaction.response.defer = AsyncMock(side_effect=_defer)

    with (
        patch("cogs.ticketbot.validate_admin", new=AsyncMock(return_value=(True, None))),
        patch("cogs.ticketbot.is_pool_healthy", return_value=True),
        patch("cogs.ticketbot.acquire_safe", side_effect=lambda _pool: _AcquireCtx(conn)),
        patch.object(TicketActionView, "_post_summary", new=AsyncMock(return_value=None)),
        patch.object(TicketActionView, "_log", new=AsyncMock()),
    ):
        button = next(child for child in view.children if child.custom_id == "ticket_close_btn")
        await button.callback(interaction)

    assert order[0] == "defer"
    assert "channel_edit" in order
    assert order.index("defer") < order.index("channel_edit")
    close_sql = conn.fetchrow.await_args_list[-1].args[0]
    assert "UPDATE support_tickets" in close_sql
    assert conn.fetchrow.await_args_list[-1].args[1] == 77
    edited_view = interaction.edit_original_response.await_args.kwargs["view"]
    assert edited_view.ticket_id == 77
    persist_close = next(c for c in view.children if c.custom_id == "ticket_close_btn")
    persist_archive = next(c for c in view.children if c.custom_id == "ticket_archive_btn")
    assert persist_close.disabled is False
    assert persist_archive.disabled is True


@pytest.mark.asyncio
async def test_wait_after_restart_updates_resolved_ticket() -> None:
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": 77})
    conn.execute = AsyncMock()
    cog = _cog_with_db(conn)
    view = TicketActionView(_bot(), ticket_id=0, cog=cog, timeout=None)
    interaction = _staff_interaction()

    with (
        patch("cogs.ticketbot.validate_admin", new=AsyncMock(return_value=(True, None))),
        patch("cogs.ticketbot.is_pool_healthy", return_value=True),
        patch("cogs.ticketbot.acquire_safe", side_effect=lambda _pool: _AcquireCtx(conn)),
        patch.object(TicketActionView, "_log", new=AsyncMock()),
    ):
        button = next(child for child in view.children if child.custom_id == "ticket_wait_btn")
        await button.callback(interaction)

    interaction.response.defer.assert_awaited()
    assert conn.execute.await_args.args[-1] == 77
    interaction.followup.send.assert_awaited()
    assert view.ticket_id == 0


@pytest.mark.asyncio
async def test_lookup_ticket_id_by_channel_without_guild() -> None:
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": 12})
    pool = MagicMock()
    with (
        patch("cogs.ticketbot.is_pool_healthy", return_value=True),
        patch("cogs.ticketbot.acquire_safe", side_effect=lambda _pool: _AcquireCtx(conn)),
    ):
        assert await lookup_ticket_id_by_channel(pool, 888, None) == 12
    assert conn.fetchrow.await_args.args[1:] == (888,)


@pytest.mark.asyncio
async def test_staff_denied_acks_without_defer() -> None:
    view = TicketActionView(_bot(), ticket_id=0, cog=_cog_with_db(), timeout=None)
    interaction = _staff_interaction()
    with patch("cogs.ticketbot.validate_admin", new=AsyncMock(return_value=(False, "no"))):
        button = next(child for child in view.children if child.custom_id == "ticket_claim_btn")
        await button.callback(interaction)
    interaction.response.send_message.assert_awaited()
    interaction.response.defer.assert_not_awaited()


@pytest.mark.asyncio
async def test_escalate_after_restart_updates_resolved_ticket() -> None:
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": 77})
    conn.execute = AsyncMock()
    cog = _cog_with_db(conn)
    cog._get_escalation_role_id.return_value = 555
    view = TicketActionView(_bot(), ticket_id=0, cog=cog, timeout=None)
    interaction = _staff_interaction()

    with (
        patch("cogs.ticketbot.validate_admin", new=AsyncMock(return_value=(True, None))),
        patch("cogs.ticketbot.is_pool_healthy", return_value=True),
        patch("cogs.ticketbot.acquire_safe", side_effect=lambda _pool: _AcquireCtx(conn)),
        patch.object(TicketActionView, "_log", new=AsyncMock()),
    ):
        button = next(child for child in view.children if child.custom_id == "ticket_escalate_btn")
        await button.callback(interaction)

    interaction.response.defer.assert_awaited()
    assert conn.execute.await_args.args[-1] == 77
    assert conn.execute.await_args.args[-2] == 555


@pytest.mark.asyncio
async def test_archive_after_restart_updates_resolved_ticket() -> None:
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": 77})
    conn.execute = AsyncMock()
    cog = _cog_with_db(conn)
    view = TicketActionView(_bot(), ticket_id=0, cog=cog, timeout=None)
    interaction = _staff_interaction()
    channel = MagicMock(spec=discord.TextChannel)
    channel.id = 888
    channel.delete = AsyncMock()
    interaction.channel = channel

    with (
        patch("cogs.ticketbot.validate_admin", new=AsyncMock(return_value=(True, None))),
        patch("cogs.ticketbot.is_pool_healthy", return_value=True),
        patch("cogs.ticketbot.acquire_safe", side_effect=lambda _pool: _AcquireCtx(conn)),
        patch.object(TicketActionView, "_send_transcript", new=AsyncMock()),
        patch.object(TicketActionView, "_log", new=AsyncMock()),
    ):
        button = next(child for child in view.children if child.custom_id == "ticket_archive_btn")
        await button.callback(interaction)

    interaction.response.defer.assert_awaited()
    assert conn.execute.await_args.args[-1] == 77
    channel.delete.assert_awaited()


@pytest.mark.asyncio
async def test_prepare_reports_missing_ticket_after_restart() -> None:
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value=None)
    cog = _cog_with_db(conn)
    view = TicketActionView(_bot(), ticket_id=0, cog=cog, timeout=None)
    interaction = _staff_interaction()

    with (
        patch("cogs.ticketbot.validate_admin", new=AsyncMock(return_value=(True, None))),
        patch("cogs.ticketbot.is_pool_healthy", return_value=True),
        patch("cogs.ticketbot.acquire_safe", side_effect=lambda _pool: _AcquireCtx(conn)),
    ):
        button = next(child for child in view.children if child.custom_id == "ticket_claim_btn")
        await button.callback(interaction)

    interaction.response.defer.assert_awaited()
    interaction.followup.send.assert_awaited()
    assert "Ticket not found" in interaction.followup.send.await_args.args[0]
    conn.execute.assert_not_called()


def test_idle_sent_view_keeps_seven_day_timeout_and_static_ids() -> None:
    view = IdleTicketView(MagicMock(), 38, 11)
    assert view.timeout == 604800
    assert view.ticket_id == 38
    assert view.guild_id == 11
    assert {child.custom_id for child in view.children} == {"idle_close", "idle_keep"}


def test_idle_viewstore_dispatch_after_simulated_restart() -> None:
    store = ViewStore(MagicMock())
    cog = MagicMock()
    persistent = IdleTicketView(cog, ticket_id=0, guild_id=0, timeout=None)
    store.add_view(persistent)
    live = IdleTicketView(cog, ticket_id=42, guild_id=11, timeout=None)
    store.add_view(live, message_id=888)

    same_process = _store_lookup(store, "idle_close", message_id=888)
    assert same_process is not None
    assert same_process.view is live
    assert same_process.view.ticket_id == 42

    after_restart = _store_lookup(store, "idle_keep", message_id=321)
    assert after_restart is not None
    assert after_restart.view is persistent
    assert after_restart.view.ticket_id == 0
    assert after_restart.view.guild_id == 0


def _idle_dm_interaction(*, ticket_id: int = 77, user_id: int = 42) -> MagicMock:
    interaction = MagicMock()
    interaction.user.id = user_id
    interaction.user.mention = f"<@{user_id}>"
    interaction.guild = None
    interaction.channel = MagicMock()
    interaction.channel.id = 9_000_001
    embed = MagicMock()
    embed.description = idle_dm_description(ticket_id, 5, "Need help")
    interaction.message.embeds = [embed]
    interaction.response.is_done = MagicMock(return_value=False)
    interaction.response.defer = AsyncMock()
    interaction.response.send_message = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


@pytest.mark.asyncio
async def test_resolve_idle_target_keeps_in_process_ids() -> None:
    view = IdleTicketView(_cog_with_db(), 42, 11, timeout=None)
    interaction = _idle_dm_interaction(ticket_id=77)
    with patch(
        "cogs.ticketbot.lookup_ticket_id_and_guild_for_user",
        new=AsyncMock(return_value=(77, 99)),
    ) as lookup:
        assert await view.resolve_idle_target(interaction) == (42, 11)
    lookup.assert_not_awaited()
    assert view.ticket_id == 42
    assert view.guild_id == 11


@pytest.mark.asyncio
async def test_resolve_idle_target_after_restart_uses_embed_and_does_not_cache() -> None:
    cog = _cog_with_db()
    view = IdleTicketView(cog, ticket_id=0, guild_id=0, timeout=None)
    interaction = _idle_dm_interaction(ticket_id=77, user_id=42)
    with patch(
        "cogs.ticketbot.lookup_ticket_id_and_guild_for_user",
        new=AsyncMock(return_value=(77, 11)),
    ) as lookup:
        assert await view.resolve_idle_target(interaction) == (77, 11)
        assert await view.resolve_idle_target(interaction) == (77, 11)
    assert lookup.await_count == 2
    lookup.assert_awaited_with(cog.db, 77, 42)
    assert view.ticket_id == 0
    assert view.guild_id == 0


@pytest.mark.asyncio
async def test_lookup_ticket_id_and_guild_for_user_queries_owner() -> None:
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": 77, "guild_id": 11})
    pool = MagicMock()
    with (
        patch("cogs.ticketbot.is_pool_healthy", return_value=True),
        patch("cogs.ticketbot.acquire_safe", side_effect=lambda _pool: _AcquireCtx(conn)),
    ):
        assert await lookup_ticket_id_and_guild_for_user(pool, 77, 42) == (77, 11)
    sql = conn.fetchrow.await_args.args[0]
    assert "support_tickets" in sql
    assert "user_id" in sql
    assert conn.fetchrow.await_args.args[1:] == (77, 42)


@pytest.mark.asyncio
async def test_idle_close_after_restart_acks_then_updates_resolved_ticket() -> None:
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": 77, "guild_id": 11})
    conn.execute = AsyncMock()
    cog = _cog_with_db(conn)
    cog.send_log_embed = AsyncMock()
    view = IdleTicketView(cog, ticket_id=0, guild_id=0, timeout=None)
    interaction = _idle_dm_interaction(ticket_id=77)
    order: list[str] = []

    async def _defer(**_kwargs):
        order.append("defer")

    async def _execute(*_args, **_kwargs):
        order.append("db")

    interaction.response.defer = AsyncMock(side_effect=_defer)
    conn.execute = AsyncMock(side_effect=_execute)

    with (
        patch("cogs.ticketbot.is_pool_healthy", return_value=True),
        patch("cogs.ticketbot.acquire_safe", side_effect=lambda _pool: _AcquireCtx(conn)),
    ):
        button = next(child for child in view.children if child.custom_id == "idle_close")
        await button.callback(interaction)

    assert order[0] == "defer"
    assert "db" in order
    assert order.index("defer") < order.index("db")
    assert conn.execute.await_args.args[-2:] == (77, 11)
    interaction.followup.send.assert_awaited()
    assert "#77" in interaction.followup.send.await_args.args[0]
    assert view.ticket_id == 0
    assert view.guild_id == 0


@pytest.mark.asyncio
async def test_idle_keep_after_restart_updates_resolved_ticket() -> None:
    conn = AsyncMock()
    conn.fetchrow = AsyncMock(return_value={"id": 77, "guild_id": 11})
    conn.execute = AsyncMock()
    cog = _cog_with_db(conn)
    view = IdleTicketView(cog, ticket_id=0, guild_id=0, timeout=None)
    interaction = _idle_dm_interaction(ticket_id=77)

    with (
        patch("cogs.ticketbot.is_pool_healthy", return_value=True),
        patch("cogs.ticketbot.acquire_safe", side_effect=lambda _pool: _AcquireCtx(conn)),
    ):
        button = next(child for child in view.children if child.custom_id == "idle_keep")
        await button.callback(interaction)

    interaction.response.defer.assert_awaited()
    assert conn.execute.await_args.args[-2:] == (77, 11)
    assert "remain open" in interaction.followup.send.await_args.args[0]
    assert view.ticket_id == 0
