"""Slash command to toggle per-user AI review preferences."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from utils.ai_preferences import (
    FEATURE_AUTOMOD_AI,
    FEATURE_VERIFICATION_AI,
    UNAVAILABLE_MSG,
    AiFeature,
    AiPrefLookup,
    load_ai_preferences,
    set_ai_preference,
)
from utils.db_helpers import get_bot_db_pool
from utils.embed_builder import EmbedBuilder
from utils.logger import logger

CUSTOM_ID_VERIFICATION = "ai_pref_toggle_verification"
CUSTOM_ID_AUTOMOD = "ai_pref_toggle_automod"


def _status_label(enabled: bool) -> str:
    return "On (AI review allowed)" if enabled else "Off (opted out)"


def build_preferences_embed(lookup: AiPrefLookup) -> discord.Embed:
    embed = EmbedBuilder.info(
        title="AI preferences",
        description=(
            "These settings apply to your Discord account in every server. "
            "Changes take effect immediately and can be reversed.\n\n"
            "**Verification screenshot review** — when Off, payment screenshots "
            "are sent to staff for manual review instead of Grok.\n"
            "**Auto-moderation AI** — when Off, only the AI analysis step is skipped. "
            "Keyword, regex, spam, and link rules still apply."
        ),
        fields=[
            {
                "name": "Verification AI",
                "value": _status_label(lookup.verification_ai_enabled),
                "inline": bool(1),
            },
            {
                "name": "Auto-moderation AI",
                "value": _status_label(lookup.automod_ai_enabled),
                "inline": bool(1),
            },
        ],
        footer="Global for your Discord user ID",
    )
    return embed


class AiPreferencesView(discord.ui.View):
    """Persistent toggle buttons for `/ai_preferences`."""

    def __init__(
        self,
        *,
        verification_enabled: bool = bool(1),
        automod_enabled: bool = bool(1),
    ):
        super().__init__(timeout=None)
        self._sync_labels(verification_enabled, automod_enabled)

    def _sync_labels(self, verification_enabled: bool, automod_enabled: bool) -> None:
        for child in self.children:
            if not isinstance(child, discord.ui.Button):
                continue
            if child.custom_id == CUSTOM_ID_VERIFICATION:
                child.label = (
                    "Verification AI: On"
                    if verification_enabled
                    else "Verification AI: Off"
                )
                child.style = (
                    discord.ButtonStyle.success
                    if verification_enabled
                    else discord.ButtonStyle.secondary
                )
            elif child.custom_id == CUSTOM_ID_AUTOMOD:
                child.label = (
                    "Auto-mod AI: On" if automod_enabled else "Auto-mod AI: Off"
                )
                child.style = (
                    discord.ButtonStyle.success
                    if automod_enabled
                    else discord.ButtonStyle.secondary
                )

    async def _toggle(
        self,
        interaction: discord.Interaction,
        feature: AiFeature,
    ) -> None:
        pool = get_bot_db_pool(interaction.client)
        current = await load_ai_preferences(pool, interaction.user.id)
        if not current.command_available:
            await interaction.response.send_message(UNAVAILABLE_MSG, ephemeral=bool(1))
            return

        if feature == FEATURE_VERIFICATION_AI:
            new_value = not current.verification_ai_enabled
        else:
            new_value = not current.automod_ai_enabled

        status = await set_ai_preference(
            pool, interaction.user.id, feature, new_value
        )
        if status != "ok":
            await interaction.response.send_message(UNAVAILABLE_MSG, ephemeral=bool(1))
            return

        updated = await load_ai_preferences(pool, interaction.user.id)
        if not updated.command_available:
            await interaction.response.send_message(UNAVAILABLE_MSG, ephemeral=bool(1))
            return

        self._sync_labels(
            updated.verification_ai_enabled, updated.automod_ai_enabled
        )
        await interaction.response.edit_message(
            embed=build_preferences_embed(updated),
            view=self,
        )

    @discord.ui.button(
        label="Verification AI: On",
        style=discord.ButtonStyle.success,
        custom_id=CUSTOM_ID_VERIFICATION,
    )
    async def toggle_verification(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._toggle(interaction, FEATURE_VERIFICATION_AI)

    @discord.ui.button(
        label="Auto-mod AI: On",
        style=discord.ButtonStyle.success,
        custom_id=CUSTOM_ID_AUTOMOD,
    )
    async def toggle_automod(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._toggle(interaction, FEATURE_AUTOMOD_AI)


class AiPreferencesCog(commands.Cog):
    """`/ai_preferences` — per-member opt-out of two AI review features."""

    def __init__(self, bot: commands.Bot):
        self.bot = bot
        try:
            self.bot.add_view(AiPreferencesView())
        except Exception as exc:
            logger.warning(
                "AiPreferencesCog: could not register AiPreferencesView: %s", exc
            )

    @app_commands.command(
        name="ai_preferences",
        description="Toggle AI review of verification screenshots and auto-moderation.",
    )
    async def ai_preferences(self, interaction: discord.Interaction) -> None:
        pool = get_bot_db_pool(self.bot)
        lookup = await load_ai_preferences(pool, interaction.user.id)
        if not lookup.command_available:
            await interaction.response.send_message(UNAVAILABLE_MSG, ephemeral=bool(1))
            return

        view = AiPreferencesView(
            verification_enabled=lookup.verification_ai_enabled,
            automod_enabled=lookup.automod_ai_enabled,
        )
        await interaction.response.send_message(
            embed=build_preferences_embed(lookup),
            view=view,
            ephemeral=bool(1),
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(AiPreferencesCog(bot))
