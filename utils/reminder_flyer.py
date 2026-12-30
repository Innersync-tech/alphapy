"""Flyer images for embed-watcher reminders (no extra DB column).

At send time a stored ``image_url`` is passed through unchanged (manual create,
dashboard edits, historical premium rows). When it is empty, a flyer is fetched
only from the exact origin message, and only when that message looks like a
watcher row: origin channel is the guild's current announcements channel, and
``created_by`` equals the origin message author (how the watcher stores rows).

Never scans channel history, never follows replies / referenced messages, and
never reads another reminder's ``image_url``.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import discord

from utils.logger import logger

_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp")


def origin_matches_embed_watcher(
    row: Mapping[str, Any] | None,
    message: Any,
    announcements_channel_id: int,
) -> bool:
    """Whether ``message`` is the watcher origin for ``row`` (author + watched channel)."""
    if not row or not message or not announcements_channel_id:
        return False
    try:
        origin_channel_id = int(row.get("origin_channel_id"))
        origin_message_id = int(row.get("origin_message_id"))
        created_by = int(row.get("created_by"))
        watched = int(announcements_channel_id)
        author_id = int(getattr(getattr(message, "author", None), "id", None))
        message_id = int(getattr(message, "id", None))
    except (TypeError, ValueError, AttributeError):
        return False
    return (
        origin_channel_id == watched
        and origin_message_id == message_id
        and created_by == author_id
    )


def extract_flyer_url_from_message(message: Any) -> str | None:
    """Return a flyer URL from this message's embeds or image attachments.

    Looks only at ``message.embeds`` and ``message.attachments``. Does not follow
    ``message.reference`` / ``referenced_message`` or read any other message.
    Prefers a full embed image over a thumbnail, then image attachments.
    """
    embeds = getattr(message, "embeds", None) or []
    for embed in embeds:
        url = _asset_url(getattr(embed, "image", None))
        if url:
            return url
    for embed in embeds:
        url = _asset_url(getattr(embed, "thumbnail", None))
        if url:
            return url
    for attachment in getattr(message, "attachments", None) or []:
        if _is_image_attachment(attachment):
            url = getattr(attachment, "url", None)
            if _http_url(url):
                return url
    return None


async def resolve_reminder_image_url(
    bot: Any,
    row: Mapping[str, Any],
    *,
    announcements_channel_id: int = 0,
) -> str | None:
    """Image URL to attach when sending ``row``.

    Stored ``image_url`` is returned as-is when present. Otherwise a flyer is
    taken from the origin message only if the row matches the embed watcher.
    """
    stored = row.get("image_url") if row else None
    if stored:
        return stored
    try:
        return await origin_flyer_for_embed_watcher(
            bot, row, announcements_channel_id=announcements_channel_id
        )
    except Exception:
        logger.debug("Could not resolve embed-watcher flyer; sending without image", exc_info=1)
        return None


async def origin_flyer_for_embed_watcher(
    bot: Any,
    row: Mapping[str, Any],
    *,
    announcements_channel_id: int = 0,
) -> str | None:
    """Fetch the origin message and return its flyer when the row is a watcher row."""
    if not row or not announcements_channel_id:
        return None
    try:
        origin_channel_id = int(row.get("origin_channel_id"))
        origin_message_id = int(row.get("origin_message_id"))
    except (TypeError, ValueError):
        return None
    if origin_channel_id != int(announcements_channel_id):
        return None

    message = await fetch_origin_message(bot, origin_channel_id, origin_message_id)
    if message is None:
        return None
    if not origin_matches_embed_watcher(row, message, announcements_channel_id):
        return None
    return extract_flyer_url_from_message(message)


async def fetch_origin_message(
    bot: Any,
    origin_channel_id: int,
    origin_message_id: int,
) -> Any | None:
    """Fetch one message by id. Does not call channel.history."""
    try:
        channel = bot.get_channel(origin_channel_id)
        if channel is None:
            fetch_channel = getattr(bot, "fetch_channel", None)
            if fetch_channel is None:
                return None
            channel = await fetch_channel(origin_channel_id)
        fetch_message = getattr(channel, "fetch_message", None)
        if fetch_message is None:
            return None
        return await fetch_message(origin_message_id)
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return None
    except Exception:
        logger.debug("Could not fetch origin message for reminder flyer", exc_info=1)
        return None


def _asset_url(asset: Any) -> str | None:
    if not asset:
        return None
    return _http_url(getattr(asset, "url", None))


def _http_url(url: Any) -> str | None:
    if isinstance(url, str) and url.startswith(("http://", "https://")):
        return url
    return None


def _is_image_attachment(attachment: Any) -> bool:
    content_type = (getattr(attachment, "content_type", None) or "").lower()
    name = (getattr(attachment, "filename", None) or "").lower()
    return content_type.startswith("image/") or name.endswith(_IMAGE_EXTENSIONS)
