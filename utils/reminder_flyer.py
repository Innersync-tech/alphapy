"""Flyer images for embed-watcher reminders.

Embed-watcher reminders are tagged with ``source='embed_watcher'`` at insert
time. Manual / dashboard creates never set that value, so they cannot piggy-back
on origin IDs (``/add_reminder link:`` also stores origin_channel_id /
origin_message_id).

At send time the flyer is read from that exact origin message only — never from
channel history, replied-to / referenced messages, or another reminder's
``image_url``.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import discord

from utils.logger import logger

EMBED_WATCHER_SOURCE = "embed_watcher"

_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif", ".webp")


def is_embed_watcher_reminder(row: Mapping[str, Any] | None) -> bool:
    """Whether the row was stored by the embed watcher (explicit source)."""
    if not row:
        return False
    return (row.get("source") or "") == EMBED_WATCHER_SOURCE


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


async def resolve_reminder_image_url(bot: Any, row: Mapping[str, Any]) -> str | None:
    """Image URL to attach when sending ``row``.

    Embed-watcher rows always fetch a fresh URL from the origin message.
    Manual rows use stored ``image_url`` only (premium-gated at create).
    """
    if is_embed_watcher_reminder(row):
        try:
            return await fetch_origin_message_flyer_url(
                bot,
                row.get("origin_channel_id"),
                row.get("origin_message_id"),
            )
        except Exception:
            logger.debug("Could not resolve embed-watcher flyer; sending without image", exc_info=1)
            return None
    stored = row.get("image_url")
    if isinstance(stored, str) and stored.strip() and _http_url(stored.strip()):
        return stored.strip()
    return None


async def fetch_origin_message_flyer_url(
    bot: Any,
    origin_channel_id: Any,
    origin_message_id: Any,
) -> str | None:
    """Fetch the origin message by id and extract its flyer, or None."""
    try:
        channel_id = int(origin_channel_id)
        message_id = int(origin_message_id)
    except (TypeError, ValueError):
        return None

    try:
        channel = bot.get_channel(channel_id)
        if channel is None:
            fetch_channel = getattr(bot, "fetch_channel", None)
            if fetch_channel is None:
                return None
            channel = await fetch_channel(channel_id)
        fetch_message = getattr(channel, "fetch_message", None)
        if fetch_message is None:
            return None
        message = await fetch_message(message_id)
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return None
    except Exception:
        logger.debug("Could not fetch origin message for reminder flyer", exc_info=1)
        return None

    return extract_flyer_url_from_message(message)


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
