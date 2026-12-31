"""Self-service data deletion command for Discord users.

Removes personal records Alphapy stores for the caller's Discord account.
Requires explicit confirmation. Does not affect Discord accounts or Innersync/web accounts.
"""


import asyncpg
import discord
from asyncpg import exceptions as pg_exceptions
from discord import app_commands
from discord.ext import commands

from utils.database_helpers import DatabaseManager
from utils.db_helpers import is_pool_healthy
from utils.gdpr_railway_purge import purge_railway_user_data
from utils.guild_logs import format_user_log_line, send_home_guild_log
from utils.innersync_identity import get_innersync_id_for_discord, invalidate_identity_cache
from utils.logger import logger

DELETE_MY_DATA_COMMAND_DESCRIPTION = (
    "Permanently delete personal data Alphapy stores for your Discord account. Cannot be undone."
)

DELETE_MY_DATA_CONFIRMATION = (
    "This permanently deletes **personal records Alphapy stores for your Discord account**:\n\n"
    "• Onboarding responses\n"
    "• Support tickets you opened and their ticket summaries\n"
    "• Command audit logs\n"
    "• Growth check-in reflections\n"
    "• AI usage records and quota counters\n"
    "• Agent session daily counters\n"
    "• Agent session history and agent memory (Supabase)\n"
    "• Automod logs and per-user automod history\n"
    "• Terms and GDPR acceptance records\n"
    "• Invite counts\n"
    "• Engagement records (badges, OG claims, challenge participation, weekly activity, streaks)\n"
    "• Verification tickets you submitted\n"
    "• Discord ↔ Innersync link for this account\n\n"
    "Reminder messages you authored are cleared and your ID is removed from those reminders "
    "and from custom commands you created. Guild reminder schedules and custom-command text stay. "
    "Your ID is also cleared on shared guild rows (settings, automod rules, challenge winners, "
    "tickets you claimed, resolved, or archived for someone else, ticket metric snapshots, "
    "and FAQ entries you created).\n\n"
    "FAQ search logs linked to your Discord ID are deleted when present. "
    "Premium subscription records are kept for 7 years as required by Belgian tax law. "
    "AI review opt-out flags from `/ai_preferences` are kept (Discord user ID and two "
    "on/off flags only) so objecting to AI review is not reversed by this deletion.\n\n"
    "⚠️ **This cannot be undone.** Your Discord account and any Innersync/web account "
    "are **not** affected.\n\n"
    "Are you sure you want to proceed?"
)

DELETE_MY_DATA_SUCCESS = (
    "✅ **Your Alphapy data for this Discord account has been deleted.**\n\n"
    "The records listed in the confirmation have been removed or anonymized. "
    "Your Discord account and any Innersync/web account are not affected. "
    "Premium subscription records and AI review opt-out flags are kept. "
    "If you have questions, contact support@innersync.tech."
)


class ConfirmDeleteView(discord.ui.View):
    """Two-button confirmation view for /delete_my_data."""

    def __init__(self, user_id: int, cog: "DeleteMyDataCog"):
        super().__init__(timeout=60)
        self.user_id = user_id
        self.cog = cog

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "This confirmation is not for you.", ephemeral=True
            )
            return False
        return True

    @discord.ui.button(label="Yes, delete my data", style=discord.ButtonStyle.danger, emoji="🗑️")
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await interaction.response.defer(ephemeral=True)
        self.stop()

        if not is_pool_healthy(self.cog.db):
            await interaction.edit_original_response(
                content=(
                    "❌ Database not available. Please run `/delete_my_data` again "
                    "or contact support@innersync.tech."
                ),
                view=None,
            )
            return

        try:
            await _purge_user_data(self.cog.db, interaction.user.id)
        except (pg_exceptions.ConnectionDoesNotExistError, pg_exceptions.InterfaceError, ConnectionResetError) as conn_err:
            logger.warning("delete_my_data: DB connection error for user %s: %s", interaction.user.id, conn_err)
            await interaction.edit_original_response(
                content=(
                    "❌ Database connection error. Please run `/delete_my_data` again "
                    "or contact support@innersync.tech."
                ),
                view=None,
            )
            return
        except Exception as exc:
            logger.error("delete_my_data: Unexpected error for user %s: %s", interaction.user.id, exc, exc_info=True)
            await interaction.edit_original_response(
                content=(
                    "❌ An error occurred. Please run `/delete_my_data` again "
                    "or contact support@innersync.tech."
                ),
                view=None,
            )
            return

        logger.info("delete_my_data: Data purge complete for user_id=%s", interaction.user.id)
        await interaction.edit_original_response(
            content=DELETE_MY_DATA_SUCCESS,
            view=None,
        )
        await send_home_guild_log(
            interaction.client,
            "User data deleted",
            (
                f"{format_user_log_line(interaction.user)}\n"
                "Confirmed `/delete_my_data`. Personal data was purged from Alphapy."
            ),
            level="warning",
            source="gdpr",
        )

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        self.stop()
        await interaction.response.edit_message(
            content="Cancelled. No data was deleted.", embed=None, view=None
        )

    async def on_timeout(self) -> None:
        self.stop()


async def _purge_user_data(pool: asyncpg.Pool, user_id: int) -> None:
    """Remove personal data for a user from Railway PostgreSQL and agent memory.

    Resolves the Innersync id before Railway rows (including ``alphapy_discord_links``)
    are deleted, then purges agent memory, then Railway. Agent-memory errors propagate
    so the confirmation UI does not report success. Railway is not run until agent
    memory succeeds, so the identity link remains available for a retry.
    ``premium_subs`` is not modified — Belgian tax law requires 7-year retention.
    See privacy-policy.md §6.
    """
    innersync_id = await get_innersync_id_for_discord(
        pool, user_id, raise_on_db_error=bool(1)
    )
    from agents.memory import purge_agent_user_data

    await purge_agent_user_data(innersync_id, discord_user_id=user_id)
    await purge_railway_user_data(pool, user_id, log_prefix="delete_my_data")
    invalidate_identity_cache(innersync_user_id=innersync_id, discord_user_id=user_id)


class DeleteMyDataCog(commands.Cog):
    """Provides the /delete_my_data slash command for self-service erasure."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.db: asyncpg.Pool | None = None
        self._db_manager = DatabaseManager("delete_my_data", bot=bot)
        self.bot.loop.create_task(self._setup())

    async def _setup(self) -> None:
        try:
            self.db = await self._db_manager.ensure_pool()
        except Exception as exc:
            logger.error("DeleteMyDataCog: DB pool creation error: %s", exc)
            self.db = None

    async def cog_unload(self) -> None:
        self.db = None

    @app_commands.command(
        name="delete_my_data",
        description=DELETE_MY_DATA_COMMAND_DESCRIPTION,
    )
    async def delete_my_data(self, interaction: discord.Interaction) -> None:
        embed = discord.Embed(
            title="🗑️ Delete My Data",
            description=DELETE_MY_DATA_CONFIRMATION,
            color=discord.Color.red(),
        )
        view = ConfirmDeleteView(user_id=interaction.user.id, cog=self)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(DeleteMyDataCog(bot))
