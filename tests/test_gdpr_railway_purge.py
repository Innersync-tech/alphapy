from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from utils.gdpr_railway_purge import (
    NULL_USER_COLUMNS,
    RETAINED_USER_LINKS,
    SCHEMA_OPTIONAL_LINKS,
    TABLES_TO_DELETE,
    USER_LINK_COLUMN_NAMES,
    classified_user_links,
    purge_railway_user_data,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_SCHEMA_GLOBS = (
    "alembic/versions/*.py",
    "cogs/inviteboard.py",
    "cogs/verification.py",
    "cogs/faq.py",
    "cogs/onboarding.py",
    "cogs/ticketbot.py",
    "utils/settings_service.py",
)

_CREATE_TABLE_HEAD_RE = re.compile(
    r"CREATE TABLE IF NOT EXISTS\s+(\w+)\s*\(",
    re.IGNORECASE,
)
_ALTER_ADD_RE = re.compile(
    r"ALTER TABLE(?: IF EXISTS)?\s+(\w+)\s+ADD COLUMN(?: IF NOT EXISTS)?\s+(\w+)",
    re.IGNORECASE,
)
_INSERT_INTO_RE = re.compile(
    r"INSERT INTO\s+(\w+)\s*\(([^)]+)\)",
    re.IGNORECASE,
)
_UPDATE_SET_RE = re.compile(
    r"UPDATE\s+(\w+)\s+SET\s+(.+?)(?:\s+WHERE\b|\s*$)",
    re.IGNORECASE | re.DOTALL,
)
_TABLE_CONSTRAINT_PREFIXES = ("PRIMARY", "UNIQUE", "CONSTRAINT", "CHECK", "FOREIGN")


def _optional_column_rows(pairs: frozenset[tuple[str, str]] | None = None) -> list[dict[str, str]]:
    target = SCHEMA_OPTIONAL_LINKS if pairs is None else pairs
    return [{"table_name": table, "column_name": column} for table, column in sorted(target)]


def _pool_with_conn(
    optional_pairs: frozenset[tuple[str, str]] | None = None,
) -> tuple[MagicMock, AsyncMock]:
    conn = AsyncMock()
    conn.execute = AsyncMock(return_value="UPDATE 1")
    conn.fetch = AsyncMock(return_value=_optional_column_rows(optional_pairs))
    txn = AsyncMock()
    txn.__aenter__ = AsyncMock(return_value=None)
    txn.__aexit__ = AsyncMock(return_value=False)
    conn.transaction = MagicMock(return_value=txn)
    pool = MagicMock()
    pool.is_closing.return_value = False
    pool.acquire.return_value.__aenter__ = AsyncMock(return_value=conn)
    pool.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    return pool, conn


def _sqls(conn: AsyncMock) -> list[str]:
    return [call.args[0] for call in conn.execute.await_args_list]


def _create_table_bodies(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for match in _CREATE_TABLE_HEAD_RE.finditer(text):
        table = match.group(1)
        start = match.end()
        depth = 1
        index = start
        while index < len(text) and depth:
            if text[index] == "(":
                depth += 1
            elif text[index] == ")":
                depth -= 1
            index += 1
        found.append((table, text[start : index - 1]))
    return found


def _split_column_defs(body: str) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    for ch in body:
        if ch == "(":
            depth += 1
            current.append(ch)
        elif ch == ")":
            depth -= 1
            current.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    if current:
        parts.append("".join(current).strip())
    return parts


def iter_declared_user_links() -> set[tuple[str, str]]:
    """Parse CREATE TABLE / ADD COLUMN from Alembic and runtime DDL for user-link columns."""
    found: set[tuple[str, str]] = set()
    files: list[Path] = []
    for pattern in _SCHEMA_GLOBS:
        files.extend(sorted(REPO_ROOT.glob(pattern)))
    for path in files:
        text = path.read_text(encoding="utf-8")
        for table, body in _create_table_bodies(text):
            for definition in _split_column_defs(body):
                first = definition.split(None, 1)[0] if definition.strip() else ""
                if not first or first.upper() in _TABLE_CONSTRAINT_PREFIXES:
                    continue
                if first in USER_LINK_COLUMN_NAMES:
                    found.add((table, first))
        for table, column in _ALTER_ADD_RE.findall(text):
            if column in USER_LINK_COLUMN_NAMES:
                found.add((table, column))
        for table, cols in _INSERT_INTO_RE.findall(text):
            for raw in cols.split(","):
                name = raw.strip().split()[0] if raw.strip() else ""
                if name in USER_LINK_COLUMN_NAMES:
                    found.add((table, name))
        for table, set_clause in _UPDATE_SET_RE.findall(text):
            for assignment in _split_column_defs(set_clause):
                name = assignment.split("=", 1)[0].strip()
                if name in USER_LINK_COLUMN_NAMES:
                    found.add((table, name))
    return found


@pytest.mark.asyncio
async def test_purge_railway_blanks_reminder_message() -> None:
    pool, conn = _pool_with_conn()
    await purge_railway_user_data(pool, 42, log_prefix="delete_my_data")
    sqls = _sqls(conn)
    reminder_sql = next(s for s in sqls if "UPDATE reminders" in s)
    assert "message = NULL" in reminder_sql
    assert "created_by = NULL" in reminder_sql
    custom_sql = next(s for s in sqls if "UPDATE custom_commands" in s)
    assert "created_by = NULL" in custom_sql
    assert "response" not in custom_sql
    assert any("alphapy_discord_links" in s for s in sqls)
    assert any("app_reflections" in s for s in sqls)
    assert all("plaintext_content" not in s for s in sqls)


@pytest.mark.asyncio
async def test_purge_railway_deletes_invite_engagement_and_verification_rows() -> None:
    pool, conn = _pool_with_conn()
    await purge_railway_user_data(pool, 42, log_prefix="delete_my_data")
    sqls = _sqls(conn)
    joined = "\n".join(sqls)
    for table in (
        "invite_tracker",
        "engagement_badges",
        "engagement_og_claims",
        "engagement_participants",
        "engagement_weekly_messages",
        "engagement_weekly_results",
        "engagement_streaks",
        "verification_tickets",
    ):
        assert any(
            "DELETE FROM" in s and table in s for s in sqls
        ), f"expected DELETE FROM {table}"
    assert "premium_subs" not in joined
    assert any(
        "DELETE FROM user_ai_preferences" in s
        and "verification_ai_enabled" in s
        and "automod_ai_enabled" in s
        for s in sqls
    )
    assert all(
        not (
            "DELETE FROM user_ai_preferences" in s
            and "verification_ai_enabled" not in s
        )
        for s in sqls
    )
    assert any("DELETE FROM" in s and "faq_search_logs" in s for s in sqls)
    assert "engagement_og_setup" not in joined
    assert "engagement_weekly_awards" not in joined


@pytest.mark.asyncio
async def test_purge_railway_anonymizes_shared_guild_columns() -> None:
    pool, conn = _pool_with_conn()
    await purge_railway_user_data(pool, 42, log_prefix="delete_my_data")
    sqls = _sqls(conn)
    assert any("UPDATE engagement_challenges" in s and "winner_id = NULL" in s for s in sqls)
    assert any("UPDATE verification_tickets" in s and "resolved_by_user_id = NULL" in s for s in sqls)
    assert any("UPDATE support_tickets" in s and "claimed_by = NULL" in s for s in sqls)
    assert any("UPDATE support_tickets" in s and "archived_by = NULL" in s for s in sqls)
    assert any("UPDATE ticket_metrics" in s and "triggered_by = NULL" in s for s in sqls)
    assert any("UPDATE faq_entries" in s and "created_by = NULL" in s for s in sqls)
    assert any("UPDATE automod_logs" in s and "moderator_id = NULL" in s for s in sqls)
    assert any("UPDATE automod_rules" in s and "created_by = NULL" in s for s in sqls)
    assert any("UPDATE automod_actions" in s and "created_by = NULL" in s for s in sqls)
    assert any("UPDATE bot_settings" in s and "updated_by = NULL" in s for s in sqls)
    assert any("UPDATE settings_history" in s and "changed_by = NULL" in s for s in sqls)


@pytest.mark.asyncio
async def test_purge_railway_skips_runtime_tables_when_missing() -> None:
    pool, conn = _pool_with_conn(optional_pairs=frozenset())
    await purge_railway_user_data(pool, 42, log_prefix="delete_my_data")
    sqls = _sqls(conn)
    assert all("invite_tracker" not in s for s in sqls)
    assert all("verification_tickets" not in s for s in sqls)
    assert all("faq_search_logs" not in s for s in sqls)
    assert all("ticket_metrics" not in s for s in sqls)
    assert all("archived_by" not in s for s in sqls)
    assert all("faq_entries" not in s for s in sqls)
    assert all("user_ai_preferences" not in s for s in sqls)
    assert any("DELETE FROM onboarding" in s for s in sqls)
    conn.fetch.assert_awaited_once()


@pytest.mark.asyncio
async def test_purge_railway_skips_missing_optional_column_only() -> None:
    pool, conn = _pool_with_conn(
        optional_pairs=frozenset({("verification_tickets", "user_id")})
    )
    await purge_railway_user_data(pool, 42, log_prefix="delete_my_data")
    sqls = _sqls(conn)
    assert any("DELETE FROM verification_tickets" in s for s in sqls)
    assert all("resolved_by_user_id" not in s for s in sqls)


@pytest.mark.asyncio
async def test_delete_my_data_uses_shared_railway_purge(monkeypatch) -> None:
    from cogs.delete_my_data import _purge_user_data

    railway = AsyncMock()
    agent = AsyncMock()
    monkeypatch.setattr("cogs.delete_my_data.purge_railway_user_data", railway)
    monkeypatch.setattr(
        "cogs.delete_my_data.get_innersync_id_for_discord",
        AsyncMock(return_value="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"),
    )
    monkeypatch.setattr("agents.memory.purge_agent_user_data", agent)
    pool = MagicMock()
    await _purge_user_data(pool, 99)
    railway.assert_awaited_once()
    assert railway.await_args.args[0] is pool
    assert railway.await_args.args[1] == 99
    agent.assert_awaited_once()


@pytest.mark.asyncio
async def test_purge_user_data_resolves_innersync_id_before_railway_purge(monkeypatch) -> None:
    from cogs.delete_my_data import _purge_user_data

    order: list[str] = []

    async def lookup(_pool, user_id, **kwargs):
        order.append("lookup")
        assert user_id == 99
        assert kwargs.get("raise_on_db_error") == bool(1)
        return "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

    async def agent(innersync_user_id, *, discord_user_id=None):
        order.append("agent")
        assert innersync_user_id == "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        assert discord_user_id == 99

    async def railway(_pool, user_id, **_kwargs):
        order.append("railway")
        assert user_id == 99

    inv = MagicMock()
    monkeypatch.setattr("cogs.delete_my_data.get_innersync_id_for_discord", lookup)
    monkeypatch.setattr("agents.memory.purge_agent_user_data", agent)
    monkeypatch.setattr("cogs.delete_my_data.purge_railway_user_data", railway)
    monkeypatch.setattr("cogs.delete_my_data.invalidate_identity_cache", inv)
    await _purge_user_data(MagicMock(), 99)
    assert order == ["lookup", "agent", "railway"]
    inv.assert_called_once()


@pytest.mark.asyncio
async def test_purge_user_data_raises_when_agent_memory_purge_fails(monkeypatch) -> None:
    from cogs.delete_my_data import _purge_user_data

    railway = AsyncMock()
    lookup = AsyncMock(return_value="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")

    async def agent(*_args, **_kwargs):
        raise RuntimeError("agent backend error")

    inv = MagicMock()
    monkeypatch.setattr("cogs.delete_my_data.get_innersync_id_for_discord", lookup)
    monkeypatch.setattr("agents.memory.purge_agent_user_data", agent)
    monkeypatch.setattr("cogs.delete_my_data.purge_railway_user_data", railway)
    monkeypatch.setattr("cogs.delete_my_data.invalidate_identity_cache", inv)

    with pytest.raises(RuntimeError, match="agent backend error"):
        await _purge_user_data(MagicMock(), 99)

    lookup.assert_awaited_once()
    railway.assert_not_awaited()
    inv.assert_not_called()


@pytest.mark.asyncio
async def test_purge_user_data_raises_when_innersync_lookup_fails(monkeypatch) -> None:
    from cogs.delete_my_data import _purge_user_data

    railway = AsyncMock()
    agent = AsyncMock()
    inv = MagicMock()

    async def lookup(*_args, **_kwargs):
        raise RuntimeError("db down")

    monkeypatch.setattr("cogs.delete_my_data.get_innersync_id_for_discord", lookup)
    monkeypatch.setattr("agents.memory.purge_agent_user_data", agent)
    monkeypatch.setattr("cogs.delete_my_data.purge_railway_user_data", railway)
    monkeypatch.setattr("cogs.delete_my_data.invalidate_identity_cache", inv)

    with pytest.raises(RuntimeError, match="db down"):
        await _purge_user_data(MagicMock(), 99)

    agent.assert_not_awaited()
    railway.assert_not_awaited()
    inv.assert_not_called()


@pytest.mark.asyncio
async def test_purge_user_data_retries_after_agent_memory_failure(monkeypatch) -> None:
    from cogs.delete_my_data import _purge_user_data

    railway = AsyncMock()
    lookup = AsyncMock(return_value="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
    agent_calls = {"n": 0}

    async def agent(*_args, **_kwargs):
        agent_calls["n"] += 1
        if agent_calls["n"] == 1:
            raise RuntimeError("agent backend error")

    monkeypatch.setattr("cogs.delete_my_data.get_innersync_id_for_discord", lookup)
    monkeypatch.setattr("agents.memory.purge_agent_user_data", agent)
    monkeypatch.setattr("cogs.delete_my_data.purge_railway_user_data", railway)

    with pytest.raises(RuntimeError, match="agent backend error"):
        await _purge_user_data(MagicMock(), 99)
    railway.assert_not_awaited()

    await _purge_user_data(MagicMock(), 99)
    assert lookup.await_count == 2
    assert agent_calls["n"] == 2
    railway.assert_awaited_once()


@pytest.mark.asyncio
async def test_confirm_does_not_report_success_when_purge_raises() -> None:
    from unittest.mock import patch

    from cogs.delete_my_data import ConfirmDeleteView, DeleteMyDataCog

    cog = MagicMock(spec=DeleteMyDataCog)
    cog.db = MagicMock()
    view = ConfirmDeleteView(user_id=5, cog=cog)
    interaction = MagicMock()
    interaction.user.id = 5
    interaction.response.defer = AsyncMock()
    interaction.edit_original_response = AsyncMock()
    log = AsyncMock()

    healthy = MagicMock(return_value=bool(1))
    with (
        patch("cogs.delete_my_data.is_pool_healthy", healthy),
        patch(
            "cogs.delete_my_data._purge_user_data",
            new=AsyncMock(side_effect=RuntimeError("agent backend error")),
        ),
        patch("cogs.delete_my_data.send_home_guild_log", new=log),
    ):
        await view.confirm.callback(interaction)

    content = interaction.edit_original_response.await_args.kwargs["content"]
    assert "error" in content.lower()
    assert "deleted" not in content.lower()
    assert "delete_my_data" in content.lower()
    assert "again" in content.lower()
    log.assert_not_awaited()


def test_confirmation_copy_matches_purge_coverage() -> None:
    from cogs.delete_my_data import (
        DELETE_MY_DATA_COMMAND_DESCRIPTION,
        DELETE_MY_DATA_CONFIRMATION,
        DELETE_MY_DATA_SUCCESS,
        DeleteMyDataCog,
    )

    assert "all your personal data" not in DELETE_MY_DATA_CONFIRMATION.lower()
    assert "faq search history" not in DELETE_MY_DATA_CONFIRMATION.lower()
    assert "faq search logs linked to your discord id are deleted" in DELETE_MY_DATA_CONFIRMATION.lower()
    assert "archived" in DELETE_MY_DATA_CONFIRMATION.lower()
    assert "invite" in DELETE_MY_DATA_CONFIRMATION.lower()
    assert "engagement" in DELETE_MY_DATA_CONFIRMATION.lower()
    assert "verification" in DELETE_MY_DATA_CONFIRMATION.lower()
    assert "premium" in DELETE_MY_DATA_CONFIRMATION.lower()
    assert "/ai_preferences" in DELETE_MY_DATA_CONFIRMATION
    assert "opt-out" in DELETE_MY_DATA_CONFIRMATION.lower()
    assert "opt-out" in DELETE_MY_DATA_SUCCESS.lower()
    assert "all your personal data" not in DELETE_MY_DATA_SUCCESS.lower()
    assert "faq search history" not in DELETE_MY_DATA_SUCCESS.lower()
    assert len(DELETE_MY_DATA_COMMAND_DESCRIPTION) <= 100
    assert DeleteMyDataCog.delete_my_data.description == DELETE_MY_DATA_COMMAND_DESCRIPTION

    from cogs.delete_my_data import ConfirmDeleteView

    labels = [
        child.label
        for child in ConfirmDeleteView(user_id=1, cog=MagicMock()).children
        if getattr(child, "label", None)
    ]
    assert "Yes, delete my data" in labels
    assert "Yes, delete everything" not in labels


def test_user_linked_schema_columns_are_classified_for_purge() -> None:
    declared = iter_declared_user_links()
    classified = classified_user_links()
    missing = declared - classified
    extra = classified - declared
    assert not missing, f"user-linked columns not classified for purge: {sorted(missing)}"
    assert not extra, f"classified columns not present in schema DDL: {sorted(extra)}"
    assert ("premium_subs", "user_id") in RETAINED_USER_LINKS
    assert ("user_ai_preferences", "user_id") in RETAINED_USER_LINKS
    assert ("user_ai_preferences", "user_id") in SCHEMA_OPTIONAL_LINKS
    assert ("user_ai_preferences", "user_id") not in TABLES_TO_DELETE
    assert ("faq_search_logs", "user_id") in TABLES_TO_DELETE
    assert ("support_tickets", "archived_by") in NULL_USER_COLUMNS
    assert ("ticket_metrics", "triggered_by") in NULL_USER_COLUMNS
    assert ("faq_entries", "created_by") in NULL_USER_COLUMNS
    assert ("invite_tracker", "user_id") in TABLES_TO_DELETE
    assert ("verification_tickets", "user_id") in TABLES_TO_DELETE
    assert ("engagement_challenges", "winner_id") in NULL_USER_COLUMNS
