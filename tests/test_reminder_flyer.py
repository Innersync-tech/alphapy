"""Send-time flyer resolution for embed-watcher reminders."""

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import discord
import pytest

from utils.reminder_flyer import (
    RESOLVER_ROW_KEYS,
    extract_flyer_url_from_message,
    origin_matches_embed_watcher,
    resolve_reminder_image_url,
    resolve_send_image_url,
)
from utils.reminder_repository import LIST_ACTIVE_COLUMNS

FLYER = "https://cdn.discordapp.com/embeds/flyer.png"
LATER_FLYER = "https://cdn.discordapp.com/embeds/later-flyer.png"
THUMB = "https://cdn.discordapp.com/embeds/thumb.png"
ATTACHMENT = "https://cdn.discordapp.com/attachments/1/2/poster.jpg"
NEIGHBOUR = "https://cdn.discordapp.com/embeds/neighbour.png"
OTHER_REMINDER = "https://cdn.discordapp.com/embeds/other-reminder.png"
MANUAL_STORED = "https://cdn.discordapp.com/embeds/manual-premium.png"
CUSTOM_STORED = "https://example.com/custom-banner.png"
STALE_CDN = "https://cdn.discordapp.com/attachments/1/2/expired.png"
AUTHOR_ID = 42
WATCHED_CHANNEL = 10
ORIGIN_MESSAGE_ID = 1


def _embed_image(url: str) -> discord.Embed:
    embed = discord.Embed(title="Event")
    embed.set_image(url=url)
    return embed


def _embed_thumb(url: str) -> discord.Embed:
    embed = discord.Embed(title="Event")
    embed.set_thumbnail(url=url)
    return embed


def _attachment(*, url: str, content_type: str | None = "image/jpeg", filename: str = "poster.jpg") -> Mock:
    att = Mock()
    att.url = url
    att.content_type = content_type
    att.filename = filename
    return att


def _message(
    *,
    embeds: list | None = None,
    attachments: list | None = None,
    referenced: Any | None = None,
    author_id: int = AUTHOR_ID,
    message_id: int = ORIGIN_MESSAGE_ID,
) -> SimpleNamespace:
    ref = None
    if referenced is not None:
        ref = SimpleNamespace(resolved=referenced, message_id=getattr(referenced, "id", 99))
    return SimpleNamespace(
        id=message_id,
        author=SimpleNamespace(id=author_id),
        embeds=embeds or [],
        attachments=attachments or [],
        reference=ref,
        referenced_message=referenced,
    )


def _not_found() -> discord.NotFound:
    response = Mock()
    response.status = 404
    response.reason = "Not Found"
    return discord.NotFound(response, {"message": "Unknown Message"})


class _Channel:
    def __init__(self, messages: dict[int, Any]) -> None:
        self._messages = messages
        self.fetch_ids: list[int] = []
        self.history_called = False

    async def fetch_message(self, message_id: int) -> Any:
        self.fetch_ids.append(int(message_id))
        if int(message_id) not in self._messages:
            raise _not_found()
        return self._messages[int(message_id)]

    def history(self, *args: Any, **kwargs: Any):
        self.history_called = 1
        raise AssertionError("must not scan channel history for reminder flyers")


class _Bot:
    def __init__(self, channel: _Channel | None, channel_id: int = WATCHED_CHANNEL) -> None:
        self._channel = channel
        self._channel_id = channel_id
        self.fetch_channel = AsyncMock(side_effect=self._fetch_channel)

    def get_channel(self, channel_id: int) -> _Channel | None:
        if self._channel is not None and int(channel_id) == self._channel_id:
            return self._channel
        return None

    async def _fetch_channel(self, channel_id: int) -> _Channel:
        if self._channel is not None and int(channel_id) == self._channel_id:
            return self._channel
        raise _not_found()


def _watcher_row(**overrides: Any) -> dict[str, Any]:
    row = {
        "created_by": AUTHOR_ID,
        "origin_channel_id": WATCHED_CHANNEL,
        "origin_message_id": ORIGIN_MESSAGE_ID,
        "image_url": None,
        "guild_id": 100,
        "channel_id": WATCHED_CHANNEL,
    }
    row.update(overrides)
    return row


def _list_active_row(**overrides: Any) -> dict[str, Any]:
    """Row shaped like ``list_active``: only columns that query actually SELECTs."""
    row = {col: None for col in LIST_ACTIVE_COLUMNS}
    row.update(
        {
            "id": 1,
            "guild_id": 100,
            "channel_id": WATCHED_CHANNEL,
            "created_by": AUTHOR_ID,
            "origin_channel_id": WATCHED_CHANNEL,
            "origin_message_id": ORIGIN_MESSAGE_ID,
            "image_url": None,
        }
    )
    row.update(overrides)
    extra = set(row) - set(LIST_ACTIVE_COLUMNS)
    if extra:
        raise AssertionError(f"row has keys list_active does not select: {sorted(extra)}")
    return row


def _apply(embed: discord.Embed, url: str | None) -> None:
    if url:
        embed.set_image(url=url)


async def _resolve(bot: Any, row: dict[str, Any], watched: int = WATCHED_CHANNEL) -> str | None:
    return await resolve_reminder_image_url(bot, row, announcements_channel_id=watched)


class TestOriginMatchesEmbedWatcher:
    def test_watcher_author_and_watched_channel(self):
        row = _watcher_row()
        msg = _message()
        assert origin_matches_embed_watcher(row, msg, WATCHED_CHANNEL)

    def test_origin_ids_alone_are_not_enough(self):
        row = _watcher_row(created_by=999)
        assert origin_matches_embed_watcher(row, _message(), WATCHED_CHANNEL) is False

    def test_wrong_announcements_channel(self):
        assert origin_matches_embed_watcher(_watcher_row(), _message(), 99) is False

    def test_empty_or_missing(self):
        assert origin_matches_embed_watcher(None, _message(), WATCHED_CHANNEL) is False
        assert origin_matches_embed_watcher(_watcher_row(), _message(), 0) is False


class TestExtractFlyerFromMessage:
    def test_later_embed_image(self):
        msg = _message(embeds=[discord.Embed(title="text only"), _embed_image(LATER_FLYER)])
        assert extract_flyer_url_from_message(msg) == LATER_FLYER

    def test_prefers_later_full_image_over_earlier_thumbnail(self):
        msg = _message(embeds=[_embed_thumb(THUMB), _embed_image(LATER_FLYER)])
        assert extract_flyer_url_from_message(msg) == LATER_FLYER

    def test_thumbnail_when_no_full_image(self):
        msg = _message(embeds=[_embed_thumb(THUMB)])
        assert extract_flyer_url_from_message(msg) == THUMB

    def test_attachment_when_embeds_have_no_image(self):
        msg = _message(
            embeds=[discord.Embed(title="announcement")],
            attachments=[_attachment(url=ATTACHMENT)],
        )
        assert extract_flyer_url_from_message(msg) == ATTACHMENT

    def test_ignores_non_image_attachment(self):
        msg = _message(
            attachments=[
                _attachment(url="https://cdn.discordapp.com/a.mp4", content_type="video/mp4", filename="a.mp4")
            ]
        )
        assert extract_flyer_url_from_message(msg) is None

    def test_no_flyer(self):
        msg = _message(embeds=[discord.Embed(title="No art")])
        assert extract_flyer_url_from_message(msg) is None

    def test_ignores_referenced_message_flyer(self):
        replied_to = _message(embeds=[_embed_image(NEIGHBOUR)], message_id=2)
        origin = _message(embeds=[], referenced=replied_to)
        assert extract_flyer_url_from_message(origin) is None


class TestListActiveResolverContract:
    def test_resolver_keys_are_selected_by_list_active(self):
        missing = set(RESOLVER_ROW_KEYS) - set(LIST_ACTIVE_COLUMNS)
        if missing:
            raise AssertionError(
                f"resolve_reminder_image_url reads {sorted(missing)} but "
                "list_active does not SELECT them"
            )
        if "created_by" not in LIST_ACTIVE_COLUMNS:
            raise AssertionError("list_active must SELECT created_by")

    def test_list_active_sql_uses_column_tuple(self):
        import inspect

        from utils import reminder_repository as repo

        src = inspect.getsource(repo.list_active)
        if "LIST_ACTIVE_COLUMNS" not in src:
            raise AssertionError("list_active must SELECT LIST_ACTIVE_COLUMNS")
        if "created_by" not in repo.LIST_ACTIVE_COLUMNS:
            raise AssertionError("created_by missing from LIST_ACTIVE_COLUMNS")


@pytest.mark.asyncio
class TestResolveReminderImageUrl:
    async def test_resolver_uses_only_list_active_columns(self):
        origin = _message(embeds=[_embed_image(FLYER)])
        channel = _Channel({1: origin})
        row = _list_active_row(image_url=None)
        url = await _resolve(_Bot(channel), row)
        assert url == FLYER
        assert channel.fetch_ids == [1]
        assert set(row) == set(LIST_ACTIVE_COLUMNS)

    async def test_non_premium_embed_watcher_gets_flyer(self):
        channel = _Channel({1: _message(embeds=[_embed_image(FLYER)])})
        url = await _resolve(_Bot(channel), _watcher_row(image_url=None))
        assert url == FLYER
        embed = discord.Embed(title="Reminder")
        _apply(embed, url)
        assert embed.image.url == FLYER

    async def test_flyer_in_later_embed(self):
        origin = _message(embeds=[discord.Embed(title="info"), _embed_image(LATER_FLYER)])
        url = await _resolve(_Bot(_Channel({1: origin})), _watcher_row())
        assert url == LATER_FLYER

    async def test_flyer_as_attachment(self):
        origin = _message(attachments=[_attachment(url=ATTACHMENT)])
        url = await _resolve(_Bot(_Channel({1: origin})), _watcher_row())
        assert url == ATTACHMENT

    async def test_existing_stored_reminder_with_empty_image_url(self):
        origin = _message(embeds=[_embed_image(FLYER)])
        url = await _resolve(_Bot(_Channel({1: origin})), _watcher_row(image_url=""))
        assert url == FLYER

    async def test_no_flyer(self):
        origin = _message(embeds=[discord.Embed(title="text")])
        url = await _resolve(_Bot(_Channel({1: origin})), _watcher_row())
        assert url is None
        embed = discord.Embed(title="Reminder")
        _apply(embed, url)
        assert not embed.image

    async def test_deleted_original_message(self):
        channel = _Channel({})
        url = await _resolve(_Bot(channel), _watcher_row())
        assert url is None
        assert channel.fetch_ids == [1]

    async def test_deleted_original_channel(self):
        bot = _Bot(channel=None)
        bot.fetch_channel = AsyncMock(side_effect=_not_found())
        url = await _resolve(bot, _watcher_row())
        assert url is None

    async def test_ignores_neighbour_message_and_other_reminder_image(self):
        origin = _message(embeds=[discord.Embed(title="no flyer")])
        neighbour = _message(embeds=[_embed_image(NEIGHBOUR)], message_id=2, author_id=AUTHOR_ID)
        channel = _Channel({1: origin, 2: neighbour})
        other_reminder = {
            "created_by": AUTHOR_ID,
            "origin_channel_id": WATCHED_CHANNEL,
            "origin_message_id": 2,
            "image_url": OTHER_REMINDER,
        }
        url = await _resolve(_Bot(channel), _watcher_row(image_url=None))
        assert url is None
        assert channel.fetch_ids == [1]
        assert channel.history_called is False
        assert other_reminder["image_url"] == OTHER_REMINDER
        embed = discord.Embed(title="Reminder")
        _apply(embed, url)
        assert not embed.image

    async def test_manual_link_different_author_does_not_use_origin_flyer(self):
        origin = _message(embeds=[_embed_image(FLYER)], author_id=AUTHOR_ID)
        channel = _Channel({1: origin})
        row = _watcher_row(created_by=999, image_url=None)
        url = await _resolve(_Bot(channel), row)
        assert url is None
        assert channel.fetch_ids == [1]

    async def test_manual_link_outside_watched_channel_does_not_fetch(self):
        origin = _message(embeds=[_embed_image(FLYER)])
        channel = _Channel({1: origin})
        row = _watcher_row(origin_channel_id=10, image_url=None)
        url = await _resolve(_Bot(channel), row, watched=99)
        assert url is None
        assert channel.fetch_ids == []

    async def test_manual_reminder_uses_stored_non_cdn_image_url_unchanged(self):
        origin = _message(embeds=[_embed_image(FLYER)])
        channel = _Channel({1: origin})
        row = {
            "created_by": 999,
            "origin_channel_id": WATCHED_CHANNEL,
            "origin_message_id": ORIGIN_MESSAGE_ID,
            "image_url": CUSTOM_STORED,
        }
        url = await _resolve(_Bot(channel), row)
        assert url == CUSTOM_STORED
        assert channel.fetch_ids == []

    async def test_dashboard_non_cdn_image_url_on_watcher_row_is_used(self):
        origin = _message(embeds=[_embed_image(FLYER)])
        channel = _Channel({1: origin})
        url = await _resolve(_Bot(channel), _watcher_row(image_url=CUSTOM_STORED))
        assert url == CUSTOM_STORED
        assert channel.fetch_ids == []

    async def test_watcher_stale_discord_cdn_prefers_fresh_origin(self):
        origin = _message(embeds=[_embed_image(FLYER)])
        channel = _Channel({1: origin})
        url = await _resolve(_Bot(channel), _watcher_row(image_url=STALE_CDN))
        assert url == FLYER
        assert channel.fetch_ids == [1]

    async def test_watcher_stale_discord_cdn_falls_back_when_origin_gone(self):
        channel = _Channel({})
        url = await _resolve(_Bot(channel), _watcher_row(image_url=STALE_CDN))
        assert url == STALE_CDN
        assert channel.fetch_ids == [1]

    async def test_watcher_stale_discord_cdn_falls_back_when_origin_has_no_flyer(self):
        origin = _message(embeds=[discord.Embed(title="text")])
        channel = _Channel({1: origin})
        url = await _resolve(_Bot(channel), _watcher_row(image_url=STALE_CDN))
        assert url == STALE_CDN

    async def test_manual_discord_cdn_stored_url_unchanged(self):
        origin = _message(embeds=[_embed_image(FLYER)])
        channel = _Channel({1: origin})
        row = {
            "created_by": 999,
            "origin_channel_id": WATCHED_CHANNEL,
            "origin_message_id": ORIGIN_MESSAGE_ID,
            "image_url": MANUAL_STORED,
            "guild_id": 100,
        }
        url = await _resolve(_Bot(channel), row)
        assert url == MANUAL_STORED

    async def test_invalid_origin_ids(self):
        url = await _resolve(_Bot(_Channel({})), _watcher_row(origin_channel_id="not-an-id"))
        assert url is None

    async def test_channel_missing_fetch_message(self):
        channel = SimpleNamespace()
        bot = SimpleNamespace(get_channel=lambda _id: channel)
        url = await _resolve(bot, _watcher_row())
        assert url is None

    async def test_fetch_channel_when_not_cached(self):
        origin = _message(embeds=[_embed_image(FLYER)])
        channel = _Channel({1: origin})

        class _UncachedBot:
            def get_channel(self, _id):
                return None

            async def fetch_channel(self, _id):
                return channel

        url = await _resolve(_UncachedBot(), _watcher_row())
        assert url == FLYER

    async def test_bot_cannot_fetch_channel(self):
        bot = SimpleNamespace(get_channel=lambda _id: None)
        url = await _resolve(bot, _watcher_row())
        assert url is None

    async def test_forbidden_origin_fetch(self):
        response = Mock()
        response.status = 403
        response.reason = "Forbidden"

        class _ForbiddenChannel:
            async def fetch_message(self, _id):
                raise discord.Forbidden(response, {"message": "Missing Access"})

        bot = SimpleNamespace(get_channel=lambda _id: _ForbiddenChannel())
        url = await _resolve(bot, _watcher_row())
        assert url is None

    async def test_unexpected_fetch_error(self):
        class _BoomChannel:
            async def fetch_message(self, _id):
                raise RuntimeError("network")

        bot = SimpleNamespace(get_channel=lambda _id: _BoomChannel())
        url = await _resolve(bot, _watcher_row())
        assert url is None

    async def test_settings_lookup_error_keeps_stored_image(self):
        def _boom(_gid):
            raise RuntimeError("settings")

        url = await resolve_send_image_url(
            _Bot(_Channel({})),
            _watcher_row(image_url=CUSTOM_STORED, created_by=999),
            load_announcements_channel_id=_boom,
        )
        assert url == CUSTOM_STORED

    async def test_settings_lookup_error_without_stored_returns_none(self):
        def _boom(_gid):
            raise RuntimeError("settings")

        url = await resolve_send_image_url(
            _Bot(_Channel({})),
            _watcher_row(image_url=None),
            load_announcements_channel_id=_boom,
        )
        assert url is None

    async def test_send_wrapper_loads_watched_channel_and_resolves(self):
        origin = _message(embeds=[_embed_image(FLYER)])
        channel = _Channel({1: origin})
        loaded: list[int] = []

        def _load(gid: int) -> int:
            loaded.append(int(gid))
            return WATCHED_CHANNEL

        url = await resolve_send_image_url(
            _Bot(channel),
            _list_active_row(),
            load_announcements_channel_id=_load,
        )
        assert url == FLYER
        assert loaded == [100]

    async def test_resolve_swallows_unexpected_errors(self):
        async def _boom(*_args, **_kwargs):
            raise RuntimeError("resolver bug")

        import utils.reminder_flyer as flyer

        original = flyer.origin_flyer_for_embed_watcher
        flyer.origin_flyer_for_embed_watcher = _boom
        try:
            url = await _resolve(_Bot(_Channel({})), _watcher_row())
        finally:
            flyer.origin_flyer_for_embed_watcher = original
        assert url is None


@pytest.mark.asyncio
async def test_store_parsed_reminder_skips_premium_and_does_not_store_image(mock_bot, monkeypatch):
    from datetime import datetime

    from cogs.embed_watcher import EmbedReminderWatcher
    from utils.timezone import BRUSSELS_TZ

    created: dict[str, Any] = {}

    async def _fake_create(_conn, **kwargs):
        created.update(kwargs)
        return 1

    watcher = EmbedReminderWatcher(mock_bot)
    watcher.db = object()
    dt = datetime(2026, 6, 1, 19, 0, tzinfo=BRUSSELS_TZ)
    parsed = {
        "datetime": dt,
        "reminder_time": dt,
        "days": [],
        "title": "Live",
        "description": "Tonight",
        "location": "-",
    }
    premium = AsyncMock(return_value=False)
    monkeypatch.setattr("cogs.embed_watcher.is_pool_healthy", lambda _db: 1)
    monkeypatch.setattr("cogs.embed_watcher.acquire_safe", _fake_acquire)
    monkeypatch.setattr("cogs.embed_watcher.reminder_repo.create", _fake_create)
    monkeypatch.setattr("utils.premium_guard.is_premium", premium)
    monkeypatch.setattr("utils.fyi_tips.send_fyi_if_first", AsyncMock())
    await watcher.store_parsed_reminder(
        parsed,
        channel=10,
        created_by=AUTHOR_ID,
        guild_id=1,
        origin_channel_id=WATCHED_CHANNEL,
        origin_message_id=55,
    )
    assert "source" not in created
    assert created["image_url"] is None
    assert created["origin_message_id"] == 55
    assert created["created_by"] == AUTHOR_ID
    premium.assert_not_called()


class _FakeAcquire:
    async def __aenter__(self):
        return object()

    async def __aexit__(self, *args):
        return False


def _fake_acquire(_pool):
    return _FakeAcquire()
