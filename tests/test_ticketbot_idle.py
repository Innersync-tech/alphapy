"""Unit tests for ticket idle-reminder day count, mentions, and copy."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from cogs.ticketbot import (
    idle_channel_allowed_mentions,
    idle_channel_content,
    idle_channel_description,
    idle_days_since,
    idle_dm_description,
    idle_reminder_day_count,
    parse_idle_ticket_id_from_embed,
)


def test_idle_days_since_increments_past_threshold():
    now = datetime(2026, 11, 29, 8, 47, tzinfo=UTC)
    assert idle_days_since(now - timedelta(days=5), now=now) == 5
    assert idle_days_since(now - timedelta(days=5, seconds=1), now=now) == 5
    assert idle_days_since(now - timedelta(days=6), now=now) == 6
    assert idle_days_since(now - timedelta(days=7, hours=3), now=now) == 7


def test_idle_days_since_handles_missing_naive_and_future():
    now = datetime(2026, 11, 29, 8, 47, tzinfo=UTC)
    assert idle_days_since(None, now=now) == 0
    naive = datetime(2026, 11, 23, 8, 47)
    assert idle_days_since(naive, now=now) == 6
    assert idle_days_since(now + timedelta(hours=1), now=now) == 0


def test_idle_reminder_day_count_never_below_threshold():
    now = datetime(2026, 11, 29, 8, 47, tzinfo=UTC)
    assert idle_reminder_day_count(now - timedelta(days=6), 5, now=now) == 6
    assert idle_reminder_day_count(None, 5, now=now) == 5


def test_idle_reminder_copy_uses_actual_day_count():
    dm = idle_dm_description(38, 6, "Need help with onboarding")
    assert "inactive for 6 days" in dm
    assert "inactive for 5 days" not in dm
    assert "#38" in dm
    assert parse_idle_ticket_id_from_embed(dm) == 38
    assert parse_idle_ticket_id_from_embed(None) is None
    assert parse_idle_ticket_id_from_embed("unrelated") is None

    assert "inactive for 5 days" in idle_channel_description(5, creator_dm_succeeded=True)
    assert "inactive for 6 days" in idle_channel_description(6, creator_dm_succeeded=True)
    assert "inactive for 7 days" in idle_channel_description(7, creator_dm_succeeded=False)


def test_idle_channel_description_depends_on_dm_success():
    notified = idle_channel_description(6, creator_dm_succeeded=True)
    assert notified == "This ticket has been inactive for 6 days. Creator has been notified."
    mentioned = idle_channel_description(6, creator_dm_succeeded=False)
    assert mentioned == "This ticket has been inactive for 6 days. Creator was mentioned in this ticket."
    assert "Creator has been notified." not in mentioned


def test_idle_channel_content_always_mentions_creator():
    creator = "<@111>"
    staff = "<@&222>"
    with_staff = idle_channel_content(creator_mention=creator, staff_role_mention=staff, ping_staff=True)
    assert creator in with_staff
    assert staff in with_staff

    staff_off = idle_channel_content(creator_mention=creator, staff_role_mention=staff, ping_staff=False)
    assert staff_off == creator
    assert staff not in staff_off

    no_role = idle_channel_content(creator_mention=creator, staff_role_mention=None, ping_staff=True)
    assert no_role == creator


def test_idle_channel_allowed_mentions_allows_creator_and_optional_role():
    creator = SimpleNamespace(id=111)
    ping_on = idle_channel_allowed_mentions(creator=creator, ping_staff=True)
    assert ping_on.users == [creator]
    assert ping_on.roles is True

    ping_off = idle_channel_allowed_mentions(creator=creator, ping_staff=False)
    assert ping_off.users == [creator]
    assert ping_off.roles is False
