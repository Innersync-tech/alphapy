"""Unit tests for ticket idle-reminder day count copy."""

from datetime import UTC, datetime, timedelta

from cogs.ticketbot import (
    idle_channel_description,
    idle_days_since,
    idle_dm_description,
    idle_reminder_day_count,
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

    channel = idle_channel_description(7)
    assert channel == "This ticket has been inactive for 7 days. Creator has been notified."
