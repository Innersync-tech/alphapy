"""Send-time flyer resolution for embed-watcher reminders."""

from datetime import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import discord
import pytest

from utils import reminder_repository as reminder_repo
from utils.reminder_flyer import (
    EMBED_WATCHER_SOURCE,
    extract_flyer_url_from_message,
    is_embed_watcher_reminder,
    resolve_reminder_image_url,
)

FLYER = "https://cdn.discordapp.com/embeds/flyer.png"
LATER_FLYER = "https://cdn.discordapp.com/embeds/later-flyer.png"
THUMB = "https://cdn.discordapp.com/embeds/thumb.png"
ATTACHMENT = "https://cdn.discordapp.com/attachments/1/2/poster.jpg"
NEIGHBOUR = "https://cdn.discordapp.com/embeds/neighbour.png"
OTHER_REMINDER = "https://cdn.discordapp.com/embeds/other-reminder.png"
MANUAL_STORED = "https://cdn.discordapp.com/embeds/manual-premium.png"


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
) -> SimpleNamespace:
    ref = None
    if referenced is not None:
        ref = SimpleNamespace(resolved=referenced, message_id=getattr(referenced, "id", 99))
    return SimpleNamespace(
        id=1,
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
    def __init__(self, channel: _Channel | None, channel_id: int = 10) -> None:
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
        "source": EMBED_WATCHER_SOURCE,
        "origin_channel_id": 10,
        "origin_message_id": 1,
        "image_url": None,
        "guild_id": 100,
        "channel_id": 10,
    }
    row.update(overrides)
    return row


def _apply(embed: discord.Embed, url: str | None) -> None:
    if url:
        embed.set_image(url=url)


class TestIdentifyEmbedWatcher:
    def test_requires_explicit_source(self):
        assert is_embed_watcher_reminder({"source": EMBED_WATCHER_SOURCE})

    def test_origin_ids_alone_are_not_enough(self):
        assert (
            is_embed_watcher_reminder(
                {
                    "source": None,
                    "origin_channel_id": 10,
                    "origin_message_id": 1,
                    "image_url": None,
                }
            )
            is False
        )

    def test_empty_or_missing_row(self):
        assert is_embed_watcher_reminder(None) is False
        assert is_embed_watcher_reminder({}) is False
        assert is_embed_watcher_reminder({"source": "manual"}) is False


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
        msg = _message(attachments=[_attachment(url="https://cdn.discordapp.com/a.mp4", content_type="video/mp4", filename="a.mp4")])
        assert extract_flyer_url_from_message(msg) is None

    def test_no_flyer(self):
        msg = _message(embeds=[discord.Embed(title="No art")])
        assert extract_flyer_url_from_message(msg) is None

    def test_ignores_referenced_message_flyer(self):
        replied_to = _message(embeds=[_embed_image(NEIGHBOUR)])
        replied_to.id = 2
        origin = _message(embeds=[], referenced=replied_to)
        origin.id = 1
        assert extract_flyer_url_from_message(origin) is None


@pytest.mark.asyncio
class TestResolveReminderImageUrl:
    async def test_non_premium_embed_watcher_gets_flyer(self):
        channel = _Channel({1: _message(embeds=[_embed_image(FLYER)])})
        bot = _Bot(channel)
        url = await resolve_reminder_image_url(bot, _watcher_row(image_url=None))
        assert url == FLYER
        embed = discord.Embed(title="⏰ Reminder")
        _apply(embed, url)
        assert embed.image.url == FLYER

    async def test_flyer_in_later_embed(self):
        origin = _message(embeds=[discord.Embed(title="info"), _embed_image(LATER_FLYER)])
        channel = _Channel({1: origin})
        url = await resolve_reminder_image_url(_Bot(channel), _watcher_row())
        assert url == LATER_FLYER

    async def test_flyer_as_attachment(self):
        origin = _message(attachments=[_attachment(url=ATTACHMENT)])
        channel = _Channel({1: origin})
        url = await resolve_reminder_image_url(_Bot(channel), _watcher_row())
        assert url == ATTACHMENT

    async def test_existing_stored_reminder_with_empty_image_url(self):
        origin = _message(embeds=[_embed_image(FLYER)])
        channel = _Channel({1: origin})
        url = await resolve_reminder_image_url(
            _Bot(channel),
            _watcher_row(image_url=""),
        )
        assert url == FLYER

    async def test_no_flyer(self):
        origin = _message(embeds=[discord.Embed(title="text")])
        channel = _Channel({1: origin})
        url = await resolve_reminder_image_url(_Bot(channel), _watcher_row())
        assert url is None
        embed = discord.Embed(title="⏰ Reminder")
        _apply(embed, url)
        assert not embed.image

    async def test_deleted_original_message(self):
        channel = _Channel({})  # fetch_message(1) → NotFound
        url = await resolve_reminder_image_url(_Bot(channel), _watcher_row())
        assert url is None
        assert channel.fetch_ids == [1]

    async def test_deleted_original_channel(self):
        bot = _Bot(channel=None)
        bot.fetch_channel = AsyncMock(side_effect=_not_found())
        url = await resolve_reminder_image_url(bot, _watcher_row())
        assert url is None

    async def test_ignores_neighbour_message_and_other_reminder_image(self):
        origin = _message(embeds=[discord.Embed(title="no flyer")])
        origin.id = 1
        neighbour = _message(embeds=[_embed_image(NEIGHBOUR)])
        neighbour.id = 2
        channel = _Channel({1: origin, 2: neighbour})
        other_reminder = {
            "source": None,
            "origin_channel_id": 10,
            "origin_message_id": 2,
            "image_url": OTHER_REMINDER,
        }
        row = _watcher_row(image_url=OTHER_REMINDER)
        url = await resolve_reminder_image_url(_Bot(channel), row)
        assert url is None
        assert channel.fetch_ids == [1]
        assert channel.history_called is False
        # Other reminder still has its own stored image; this send must not use it.
        assert other_reminder["image_url"] == OTHER_REMINDER
        embed = discord.Embed(title="⏰ Reminder")
        _apply(embed, url)
        assert not embed.image

    async def test_manual_reminder_does_not_fetch_origin_flyer(self):
        origin = _message(embeds=[_embed_image(FLYER)])
        channel = _Channel({1: origin})
        bot = _Bot(channel)
        row = {
            "source": None,
            "origin_channel_id": 10,
            "origin_message_id": 1,
            "image_url": None,
        }
        url = await resolve_reminder_image_url(bot, row)
        assert url is None
        assert channel.fetch_ids == []
        assert channel.history_called is False

    async def test_manual_reminder_uses_stored_image_url_only(self):
        origin = _message(embeds=[_embed_image(FLYER)])
        channel = _Channel({1: origin})
        row = {
            "source": None,
            "origin_channel_id": 10,
            "origin_message_id": 1,
            "image_url": MANUAL_STORED,
        }
        url = await resolve_reminder_image_url(_Bot(channel), row)
        assert url == MANUAL_STORED
        assert channel.fetch_ids == []

    async def test_embed_watcher_ignores_stored_image_url_when_origin_has_none(self):
        origin = _message()
        channel = _Channel({1: origin})
        url = await resolve_reminder_image_url(
            _Bot(channel),
            _watcher_row(image_url=OTHER_REMINDER),
        )
        assert url is None

    async def test_invalid_origin_ids(self):
        url = await resolve_reminder_image_url(
            _Bot(_Channel({})),
            _watcher_row(origin_channel_id="not-an-id", origin_message_id=1),
        )
        assert url is None

    async def test_channel_missing_fetch_message(self):
        channel = SimpleNamespace()  # no fetch_message
        bot = SimpleNamespace(get_channel=lambda _id: channel)
        url = await resolve_reminder_image_url(bot, _watcher_row())
        assert url is None

    async def test_fetch_channel_when_not_cached(self):
        origin = _message(embeds=[_embed_image(FLYER)])
        channel = _Channel({1: origin})

        class _UncachedBot:
            def get_channel(self, _id):
                return None

            async def fetch_channel(self, _id):
                return channel

        url = await resolve_reminder_image_url(_UncachedBot(), _watcher_row())
        assert url == FLYER

    async def test_bot_cannot_fetch_channel(self):
        bot = SimpleNamespace(get_channel=lambda _id: None)  # no fetch_channel
        url = await resolve_reminder_image_url(bot, _watcher_row())
        assert url is None

    async def test_forbidden_origin_fetch(self):
        response = Mock()
        response.status = 403
        response.reason = "Forbidden"

        class _ForbiddenChannel:
            async def fetch_message(self, _id):
                raise discord.Forbidden(response, {"message": "Missing Access"})

        bot = SimpleNamespace(get_channel=lambda _id: _ForbiddenChannel())
        url = await resolve_reminder_image_url(bot, _watcher_row())
        assert url is None

    async def test_unexpected_fetch_error(self):
        class _BoomChannel:
            async def fetch_message(self, _id):
                raise RuntimeError("network")

        bot = SimpleNamespace(get_channel=lambda _id: _BoomChannel())
        url = await resolve_reminder_image_url(bot, _watcher_row())
        assert url is None

    async def test_manual_ignores_non_http_stored_url(self):
        url = await resolve_reminder_image_url(
            _Bot(_Channel({})),
            {"source": None, "image_url": "javascript:alert(1)"},
        )
        assert url is None

    async def test_resolve_swallows_unexpected_errors(self):
        async def _boom(*_args, **_kwargs):
            raise RuntimeError("resolver bug")

        import utils.reminder_flyer as flyer

        original = flyer.fetch_origin_message_flyer_url
        flyer.fetch_origin_message_flyer_url = _boom
        try:
            url = await resolve_reminder_image_url(_Bot(_Channel({})), _watcher_row())
        finally:
            flyer.fetch_origin_message_flyer_url = original
        assert url is None


@pytest.mark.asyncio
async def test_create_persists_embed_watcher_source():
    captured: dict[str, Any] = {}

    class _Conn:
        async def fetchval(self, query: str, *params: Any) -> int:
            captured["query"] = query
            captured["params"] = params
            return 7

    rid = await reminder_repo.create(
        _Conn(),
        guild_id=1,
        name="Event",
        channel_id=10,
        reminder_time=time(18, 0),
        call_time=time(19, 0),
        days=[],
        message="hi",
        created_by=5,
        origin_channel_id=10,
        origin_message_id=99,
        source=EMBED_WATCHER_SOURCE,
    )
    assert rid == 7
    assert "source" in captured["query"]
    assert captured["params"][-1] == EMBED_WATCHER_SOURCE


@pytest.mark.asyncio
async def test_store_parsed_reminder_tags_source_and_skips_premium(mock_bot, monkeypatch):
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
        created_by=123,
        guild_id=1,
        origin_channel_id=10,
        origin_message_id=55,
    )
    assert created["source"] == EMBED_WATCHER_SOURCE
    assert created["image_url"] is None
    assert created["origin_message_id"] == 55
    premium.assert_not_called()


class _FakeAcquire:
    async def __aenter__(self):
        return object()

    async def __aexit__(self, *args):
        return False


def _fake_acquire(_pool):
    return _FakeAcquire()
