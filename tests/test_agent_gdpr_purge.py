from __future__ import annotations

from unittest.mock import MagicMock

import pytest


@pytest.mark.asyncio
async def test_purge_agent_user_data_local_by_innersync_id(monkeypatch) -> None:
    import config
    from agents.memory import (
        clear_local_store,
        create_session,
        get_user_memory,
        patch_user_memory,
        purge_agent_user_data,
    )

    monkeypatch.setattr(config, "ALPHAPY_AGENTS_MEMORY_BACKEND", "memory")
    clear_local_store()

    user_id = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    await patch_user_memory(user_id, "reflection", {"session_count": 2})
    await create_session(
        innersync_user_id=user_id,
        discord_user_id=123456789,
        guild_id=1,
        agent_name="reflection",
    )

    await purge_agent_user_data(user_id)

    assert await get_user_memory(user_id, "reflection") == {}
    from agents.memory import get_active_session

    assert await get_active_session(user_id, "reflection") is None


@pytest.mark.asyncio
async def test_purge_agent_user_data_local_by_discord_id(monkeypatch) -> None:
    import config
    from agents.memory import (
        clear_local_store,
        create_session,
        get_user_memory,
        patch_user_memory,
        purge_agent_user_data,
    )

    monkeypatch.setattr(config, "ALPHAPY_AGENTS_MEMORY_BACKEND", "memory")
    clear_local_store()

    user_id = "bbbbbbbb-bbbb-cccc-dddd-eeeeeeeeeeee"
    await patch_user_memory(user_id, "reflection", {"session_count": 1})
    await create_session(
        innersync_user_id=user_id,
        discord_user_id=987654321,
        guild_id=1,
        agent_name="reflection",
    )

    await purge_agent_user_data(None, discord_user_id=987654321)

    assert await get_user_memory(user_id, "reflection") == {}


@pytest.mark.asyncio
async def test_purge_agent_user_data_requires_identifier() -> None:
    from agents.memory import purge_agent_user_data

    with pytest.raises(ValueError, match="requires"):
        await purge_agent_user_data()


@pytest.mark.asyncio
async def test_purge_agent_user_data_local_covers_discord_tied_sessions(monkeypatch) -> None:
    import config
    from agents.memory import (
        clear_local_store,
        create_session,
        get_active_session,
        get_user_memory,
        patch_user_memory,
        purge_agent_user_data,
    )

    monkeypatch.setattr(config, "ALPHAPY_AGENTS_MEMORY_BACKEND", "memory")
    clear_local_store()

    linked = "cccccccc-bbbb-cccc-dddd-eeeeeeeeeeee"
    drifted = "dddddddd-bbbb-cccc-dddd-eeeeeeeeeeee"
    await patch_user_memory(linked, "reflection", {"session_count": 1})
    await patch_user_memory(drifted, "reflection", {"session_count": 1})
    await create_session(
        innersync_user_id=linked,
        discord_user_id=111222333,
        guild_id=1,
        agent_name="reflection",
    )
    await create_session(
        innersync_user_id=drifted,
        discord_user_id=111222333,
        guild_id=1,
        agent_name="reflection",
    )

    await purge_agent_user_data(linked, discord_user_id=111222333)

    assert await get_user_memory(linked, "reflection") == {}
    assert await get_user_memory(drifted, "reflection") == {}
    assert await get_active_session(linked, "reflection") is None
    assert await get_active_session(drifted, "reflection") is None


@pytest.mark.asyncio
async def test_purge_agent_clears_memory_before_sessions(monkeypatch) -> None:
    import config
    from agents import memory as mem

    monkeypatch.setattr(config, "ALPHAPY_AGENTS_MEMORY_BACKEND", "supabase")
    monkeypatch.setattr(mem, "_use_supabase", lambda: bool(1))

    order: list[str] = []

    async def collect(_innersync, _discord):
        order.append("collect")
        return {"aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"}

    async def clear_memory(_uid):
        order.append("memory")

    async def delete_sessions(_innersync, *, discord_user_id=None):
        order.append("sessions")

    monkeypatch.setattr(mem, "_collect_innersync_user_ids_for_purge", collect)
    monkeypatch.setattr(mem, "clear_all_user_memory", clear_memory)
    monkeypatch.setattr(mem, "_delete_agent_sessions", delete_sessions)

    await mem.purge_agent_user_data(
        "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", discord_user_id=42
    )
    assert order == ["collect", "memory", "sessions"]


@pytest.mark.asyncio
async def test_purge_agent_fails_when_supabase_unconfigured(monkeypatch) -> None:
    import config
    from agents.memory import purge_agent_user_data
    from utils.supabase_client import SupabaseConfigurationError

    monkeypatch.setattr(config, "ALPHAPY_AGENTS_MEMORY_BACKEND", "supabase")
    monkeypatch.setattr("agents.memory._use_supabase", lambda: False)

    with pytest.raises(SupabaseConfigurationError, match="not configured"):
        await purge_agent_user_data("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", discord_user_id=1)


@pytest.mark.asyncio
async def test_delete_agent_sessions_filters_innersync_and_discord(monkeypatch) -> None:
    import config
    from agents import memory as mem

    monkeypatch.setattr(config, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(mem, "_headers", lambda prefer=None: {"apikey": "x"})
    captured: list[dict[str, str]] = []

    class _Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def delete(self, url, headers=None, params=None):
            captured.append(params)
            response = MagicMock()
            response.raise_for_status = MagicMock()
            return response

    monkeypatch.setattr(mem.httpx, "AsyncClient", _Client)
    await mem._delete_agent_sessions("aaa-bbb", discord_user_id=123)
    assert captured == [
        {"innersync_user_id": "eq.aaa-bbb"},
        {"discord_user_id": "eq.123"},
    ]
