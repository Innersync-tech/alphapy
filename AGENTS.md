# AGENTS.md

## 🧠 Innersync • Alphapy Bot – AI Agent Manifest

This document describes the active AI agents and modular features of the Innersync • Alphapy Discord Bot.

### Default branch: `main` (not `master`)

All PRs target `main`. The `master` branch exists but is not the default.

### Codebase language: English only (no Dutch/NL)

**The entire codebase is in English.** Do not introduce Dutch in:
- Source code, comments, docstrings
- User-facing strings (embeds, buttons, commands, error messages)
- Log messages and operational logs

This applies even when the user speaks Dutch in chat or in instructions. Keep all code, comments, and in-app text in English. Exceptions: display labels that are intentionally in another language (e.g. language names like "Nederlands", "Español" in onboarding options) are allowed.

---

## 🔗 Agent: InnersyncIdentity
- **Path**: `cogs/innersync_identity.py`, `utils/innersync_identity.py`, `utils/core_discord_integration.py`, `webhooks/discord_link.py`
- **Purpose**: Maps Discord snowflakes to Innersync user ids (Supabase Auth `sub`) for cross-product identity
- **Storage**: PostgreSQL table `alphapy_discord_links` (Railway; migration `023_alphapy_discord_links`)
- **Commands**: `/link` (Core link-session URL, rate limited), `/unlink` (purge Railway `app_reflections` + soft-revoke `reflection_alphapy_consent`, then Core `POST /integrations/discord/unlink`; fail-closed if purge fails), `/profile` (Core bot-profile when configured)
- **API**: Reminder and dashboard flows resolve JWT `sub` → Discord via `alphapy_discord_links` only (`resolve_innersync_jwt_sub_to_discord_int` / `get_innersync_id_for_discord`; both default `allow_profile_fallback=False`). Legacy `profiles.discord_id` is opt-in only (e.g. `/unlink` hint). One-off backfill: `scripts/backfill_discord_links_from_profiles.py` — run before flipping prod to links-only.
- **Locale**: `utils/platform_locale.py` reads Core `bot-profile.locale` (`nl-BE` \| `en`, default `en`). Unlinked Discord → `en`. Agent replies use `locale_output_instruction`. Tier-2 distill uses `distill_locale_output_instruction` (new labels follow locale; stored catalog phrases stay). Not Discord guild language.
- **Webhooks**: `POST /webhooks/discord-link` (HMAC `DISCORD_LINK_WEBHOOK_SECRET`) — Core sends `event: link` or `event: unlink`; unlink first purges `app_reflections` (500 if purge fails), then deletes `alphapy_discord_links`; may DM the user
- **Logging**: `/link` (session started) and successful `/unlink` post only to the home guild (`MAIN_GUILD_ID`) log channel via `send_home_guild_log` — never to third-party guilds
- **GDPR**: `alphapy_discord_links` rows purged with other Railway PII via `/delete_my_data`; Supabase `agent_sessions` / `agent_memory` purged via `agents/memory.purge_agent_user_data()`

---

## 📣 Agent: EmbedReminderWatcher
- **Path**: `cogs/embed_watcher.py`, `utils/embed_parser.py`, `utils/reminder_flyer.py`
- **Purpose**: Detects new announcement embeds (and optional plain-text posts when `embedwatcher.non_embed_enabled`) and automatically creates reminders
- **Triggers**: `on_message` → embed or plain-text parsing
- **Storage**: PostgreSQL (reminders table)
- **Enable gate**: `embedwatcher.enabled` (default true). When false, the watcher does not create reminders; shared `MODULE_DISABLED_MSG` for related user surfaces. See `docs/configuration.md` module enable contract.
- **Special parsing**: Title, time, days, location via NLP. Shared parser is `utils/embed_parser.py`. Plain-text announcements prefer a first line starting with 📢 as the title; 🕢 / 📍 lines feed time and location; Discord mentions are stripped before the title/body split (`extract_plain_text_title_description()`).
- **Helper**: `parse_embed_for_reminder()` + `_short_title_for_reminder_name()` + `extract_plain_text_title_description()` (plain-text announcements)
- **Flyer**: no extra DB column. Send-time resolution lives in `utils/reminder_flyer.py`. Send path uses `list_active` columns including `created_by`. Stored non-CDN `image_url` is passed through. Empty `image_url`, or a watcher row with a Discord CDN URL, fetches that exact origin message when `origin_channel_id` is the guild's `embedwatcher.announcements_channel_id` and `created_by` equals the origin author. Not premium-gated. No flyer / deleted origin → send without an image (or keep the stored CDN URL). Settings lookup errors keep a stored image. Does not scan history, follow replies, or reuse another reminder's image. Dashboard custom `image_url` on a watcher row is honoured. Manual image create stays premium-gated.
- **Message formatting**: `_format_message_paragraphs()` for readable paragraphs + timezone bullet splits
- **Logging**: Guild `system.log_channel_id` with `safe_embed_text(..., 1024)`. Failed parse attempts go to `embedwatcher.failed_parse_log_channel_id` when set (Dashboard Embed Watcher; no slash command), else the same system log channel.
- **Known Issues**: Timezone parsing is critical

---

## 🧾 Agent: ReminderManager
- **Path**: `cogs/reminders.py`, `utils/reminder_quota.py`, `utils/reminder_flyer.py`, `dashboard_guild_crud.py` (Sprint 3b)
- **Purpose**: Slash commands for manual reminder management + dashboard guild CRUD
- **Commands**: `/add_reminder`, `/add_live_session`, `/edit_live_session`, `/delete_live_session`, `/reminder_list`, `/reminder_edit`, `/reminder_delete`
- **LiveSessionPresets**: `/add_live_session` creates a recurring live-session reminder (fixed message, optional image; premium for images); `/edit_live_session` and `/delete_live_session` manage preset entries directly
- **Quota**: Free tier `REMINDER_LIMIT` (10 active; `completed IS NOT TRUE` rows count) via `get_reminder_quota_block_message` — shared by Discord and dashboard create
- **Mark-done**: `reminders.completed` (migration `026`); dashboard `PUT …/reminders/{id}` accepts `completed` for one-offs
- **Dashboard**: Sprint 3b routes under `/api/dashboard/{guild_id}/reminders*`; `channel_id` must belong to the guild (`_ensure_channel_in_guild` → `400` / `503`)
- **Interaction**: Shares parser with EmbedReminderWatcher
- **Embeds**: Title max 240 chars, location max 1024 chars

---

## 🎫 Agent: TicketBot
- **Path**: `cogs/ticketbot.py`, `cogs/configuration.py`
- **Purpose**: Guild support tickets with persistent channel buttons, idle reminders, optional Grok summaries, and FAQ proposals
- **Commands**: `/ticket`, `/ticket_panel_post`, `/ticket_stats`, `/ticket_status` (`id`, optional `escalate_to`); admin `/ticketbot show|set_category|set_staff_role|set_escalation_role|set_idle_ping_staff`
- **Channel UI**: Persistent `TicketActionView` (`timeout=None`, `bot.add_view`) — Claim, Close, Wait for user, Escalate, **Archive ticket** (post-close; deletes the channel), **Suggest reply** (staff, ephemeral Grok draft; no reflection context). After restart, `ticket_id` is resolved from `support_tickets.channel_id`. Panel **Create ticket** (`ticket_open_btn` / `TicketOpenView`) is also persistent. `/ticket_stats` `StatsView` buttons (`stats_7d` / `stats_30d` / all-time) use a short timeout and are **not** restart-safe.
- **Idle loop**: Uses `support_tickets.updated_at` for elapsed idle days (`idle_days_since`). After `ticketbot.idle_days_threshold` (default 5, Dashboard/API; min 1 / max 30) the creator is DM'd (Close Ticket / Keep Open via persistent `IdleTicketView`) and mentioned in-channel; staff role ping is gated by `ticketbot.idle_ping_staff` (default on; `/ticketbot set_idle_ping_staff`). Auto-close after `ticketbot.auto_close_days_threshold` (default 14; min 1 / max 90).
- **Storage**: Railway `support_tickets`, `ticket_summaries`
- **Premium**: Ticket Grok summaries gated on `guild_has_premium()`
- **Enable gate**: `ticketbot.enabled` (default on). When off, member ticket start refuses with `MODULE_DISABLED_MSG`; admin `/ticketbot` config stays available.

---

## 🚀 Agent: GrokInteraction
- **Purpose**: AI functionality with Grok
- **Commands**: `/learn_topic`, `/gptstatus`
- **Enable gate**: `gpt.enabled` (default true). When false, `/learn_topic` refuses with `MODULE_DISABLED_MSG`. `/gptstatus` remains available for ops.
- **Outages**: `gpt/errors.py` classifies credits / bad key / 5xx as `offline` (`ERR_GROK_OFFLINE`); rate limits as `rate_limited`. `ask_gpt` raises `GrokUnavailableError` (never returns fallback text as a model reply). Operators see last `kind` on `/gptstatus`.

---

## 🌱 Agent: GrowthCheckIn
- **Path**: `cogs/growth.py`
- **Purpose**: Personal growth guidance via Grok, with optional community sharing
- **Commands**: `/growthcheckin`, `/growthhistory`
- **Premium**: Mockingbird spicy mode for premium users
- **Reflection context**: Past reflections (Supabase `reflections_shared` + `app_reflections`) are automatically injected into the Grok prompt via `ask_gpt(include_reflections=True)`. The prompt explicitly instructs Grok to reference recurring patterns and progress.
- **Sharing**: After the AI response, users see a `GrowthShareView` (ephemeral) with three options: share anonymously, share with display name, or keep private. The share posts a Discord embed (goal / obstacle / feeling / Grok response) to the configured `growth.log_channel_id`. If no channel is configured, the share option is not shown.
- **Enable gate**: `growth.enabled` (default true). When false, `/growthcheckin` and `/growthhistory` refuse with an ephemeral message; Growth modal submit and share buttons re-check. Admin `/growth set_channel` stays available. Dashboard Disable writes the same flag; the bot reloads settings via `ensure_fresh` / invalidate-cache (not only at startup).
- **History**: `/growthhistory` reads plaintext rows from Railway `growth_checkins` (migration `025`). It does **not** read Supabase `reflections` — App vault fields may be zero-knowledge encrypted and are not decryptable by the bot.
- **Storage**: Each `/growthcheckin` inserts `goal` / `obstacle` / `feeling` / `grok_response` into Railway `growth_checkins` (canonical). Optional Supabase `reflections` sync remains for AI context when a profile is linked — **not** the Hermit progress source of truth.
- **Hermit/Core broker**: `GET /api/hermit/growth-checkins` (service `API_KEY`) exposes Railway rows for Core `GET /integrations/hermit/growthcheckins`.
- **Admin config**: `/growth set_channel [#channel]` — provide a channel to set it, or omit to clear the configuration.
- **GDPR**: `growth_checkins` purged with other Railway PII via `/delete_my_data` (`utils/gdpr_railway_purge.py`). There is no inbound Supabase `USER_DELETED` webhook.

---

## 🤖 Agent: AlphapyAgents (multi-user closed loop)
- **Path**: `agents/`, `cogs/agents.py`, `agents/fatigue_ui.py`, `docs/alphapy-agents-architecture.md`
- **Purpose**: Per-user agent sessions with modular skills, durable memory, and Hermit event emission — distinct from personal **Hermes** (Nous Research) on VPS
- **Commands**: `/agent list`, `/agent start`, `/agent continue`, `/agent end`, `/agent status`, `/agent nudges enable|disable`
- **Admin config**: `/config agents show`, `/config agents toggle`
- **Check-in nudges (Phase 5A)**: Opt-in Discord DMs (`agent_prefs.agent_nudges_enabled`, default off). Hourly loop sends at most one fixed English invite embed per Europe/Brussels calendar day in the 20:00 local hour (`NUDGE_LOCAL_HOUR`, `agents/nudges.py` + Railway `agent_nudge_state`, Alembic `027`). No Grok / no journal text. Requires `/link` + mutual guild with `agents.enabled`. Does not consume session quota. GDPR: `agent_nudge_state` purged with Railway PII.
- **Energy check-in**: When energy prefs are missing or older than 24h, `/agent start` shows an ephemeral 1–5 + Skip prompt (`FatigueQuickCheckView`). Persistent View (`timeout=None`, `alphapy:fatigue:*` custom_ids) registered in `utils/lifecycle.py` Phase 6; pending start state is in-process (120s TTL). After redeploy, expired prompts ask the user to run `/agent start` again. Saves merge into existing `app_user_settings.agent_prefs` via `merge_agent_prefs_fields` (fail-closed if prefs cannot be loaded — never overwrites App Tier 1 fields with energy-only data).
- **Safety policy**: `agents/policy.py` (`AGENT_SAFETY_RULES` + `build_agent_system_prompt()`); see `docs/agents-safety-guidelines.md` and [Innersync-meta AGENT-SAFETY-POLICY](https://github.com/Innersync-tech/Innersync-meta/blob/main/AGENT-SAFETY-POLICY.md)
- **Agents**: `reflection` (journal sync; trade agents deferred)
- **Skills**: `inner_voice`, `inner_critic_dialogue`, `avoidance_processor`, `fatigue_check`, `chain_breaker_micro`, `journal_sync`
- **Tier 2 dialogue skills**: mirror inner-conflict patterns + one micro-step. Only `avoidance_processor` and `chain_breaker_micro` set `skill_insight_candidates` (`inner_critic_dialogue` does not append insights). The skill second patch on `/agent end` requires `learn_from_shared_enabled(prefs)` **and** active consent IDs **and** non-empty journal context — `learn_from_patterns` / `agent_writeback_enabled` alone do not gate it.
- **Session timeline**: `agent_sessions.memory_patch.session_insight_snapshot` (max 5 insight chips per session for App BFF)
- **Memory Vault graph push**: on `/agent end`, Tier-2 insight labels (+ `active_themes`) → Core `POST /integrations/platform/agent-graph/write` (`source=agent_chat`, `theme_source=tier2`, metadata only). Gate: `ALPHAPY_MEMORY_GRAPH_PUSH` (default on when `CORE_API_URL` + `ALPHAPY_SERVICE_KEY` set). Fail-open — never blocks session end. Client: `utils/core_agent_graph.py` (`theme_key` parity with Core `_theme_key`).
- **Tier-2 distill catalog**: `/agent end` injects current `derived_profile.insights` (≤20) into the same Grok distill call. Same lived mechanism → exact stored label (`+0.08`); different friction or doubt → new label. Catalog language is sticky (first write wins); locale only invents a phrase when the mechanism is new. No cosine merge. Distill defines `trigger` (cue that sets a pattern off) vs `habit` (what you then do) so new insights can fill the Triggers group.
- **Session write-back**: `agent_prefs.agent_writeback_enabled` (App `/dashboard/agent` Learning, default off). When on, `/agent end` may distill labels from the session transcript into Patterns even without shared reflections. Legacy `learn_from_shared` still requires active consent + journal context.
- **Pattern context**: `agents/pattern_loader.py` reads Tier-2 `derived_profile.insights` only (never graph progress / heuristic labels); prefs `learn_from_patterns` / fallback `learn_from_shared`. Distill `INSIGHT_TYPE_RULES` define trigger (cue) vs habit (reaction).
- **Output locale**: agent replies follow Innersync ID `preferences.locale` via `locale_output_instruction`. `/agent end` distill uses `distill_catalog_system_rules` (keep-apart last) so stored labels are not translated (see InnersyncIdentity)
- **Memory**: Supabase `agent_sessions` + `agent_session_messages` (ephemeral, Core `0023`) + `agent_memory` (Tier 1–3); `ALPHAPY_AGENTS_MEMORY_BACKEND=memory` for dev/tests
- **Gates**: `ALPHAPY_AGENTS_ENABLED` (global), `agents.enabled` per guild, `/link` required
- **Rate limits**: `/agent start` only — `check_and_increment_agent_session_quota()` + Railway `agent_session_usage` (migration 024); see `AGENT_DAILY_SESSION_LIMIT` in `utils/premium_tiers.py`
- **GDPR**: `purge_agent_user_data()` on `/delete_my_data`; see `agents/memory.py`

---

## ⚡ Agent: Premium
- **Path**: `cogs/premium.py`, `utils/premium_guard.py`, `utils/premium_tiers.py`, `webhooks/premium_invalidate.py`, `webhooks/founder.py`
- **Purpose**: Tier UX and access control (used by reminders, growth, embed watcher, onboarding)
- **Model**: One active subscription per user, applied to one guild, transferable via `/premium_transfer`
- **Tiers**: `free` (0) → `monthly` (1) → `yearly` (2) → `lifetime` (3). Constants in `utils/premium_tiers.py`: `TIER_RANK`, `GPT_DAILY_LIMIT` (free: 5, monthly: 25, yearly/lifetime: unlimited), `REMINDER_LIMIT` (free: 10, others: unlimited), `AGENT_DAILY_SESSION_LIMIT` (free: 10 `/agent start`/day, monthly: 25, yearly/lifetime: unlimited)
- **Commands**: `/premium`, `/premium_check`, `/my_premium`, `/premium_transfer`
- **Guard**: `is_premium()` with Core-API fallback + local cache + TTL; `invalidate_premium_cache(user_id, guild_id?)` for webhook-driven invalidation. New helpers: `get_user_tier()`, `user_has_tier()`, `check_and_increment_gpt_quota()` (tracks daily GPT calls in `gpt_usage` table, fails open on DB error), `check_and_increment_agent_session_quota()` (daily `/agent start` cap in `agent_session_usage`, fails open on DB error)
- **Guild-level cache**: `guild_has_premium(guild_id)` now uses its own TTL cache (guild-scoped) with invalidation wired into `invalidate_premium_cache(...)` and observability counters (`premium_guild_cache_*`)
- **Quota enforcement**: GPT daily limit checked in `gpt/helpers.py:ask_gpt()` for user-initiated calls; reminder limit checked in `cogs/reminders.py` before insert; ticket GPT summaries gated on `guild_has_premium()`
- **Expiry warnings**: `check_expiry_warnings` background task (24h loop) sends DM 7 days before expiry; tracks `expiry_warning_sent_at` on `premium_subs` to avoid duplicates
- **Early bird**: `/premium` embed checks `POST /billing/early-bird/validate` on Core-API (cached 5 min, fails open) via `CORE_API_PAYMENTS_TOKEN`; shows early bird prices while spots remain, regular prices after sellout
- **Webhooks (Core → Alphapy)**:
  - `POST /webhooks/premium-invalidate`: payload `user_id`, optional `guild_id`. Clears premium cache so next check refetches from Core/DB. HMAC via `X-Webhook-Signature`; optional `PREMIUM_INVALIDATE_WEBHOOK_SECRET`.
  - `POST /webhooks/founder`: payload `user_id`, optional `message`. Sends founder welcome DM. HMAC via `X-Webhook-Signature`; optional `FOUNDER_WEBHOOK_SECRET`.

---

## 🔐 Agent: GDPRHandler
- **Purpose**: GDPR compliance — post the data processing agreement, track member acceptances
- **Commands**: `/gdpr post`, `/gdpr toggle`, `/gdpr set_channel`, `/gdpr show`
- **Shared helpers**: `utils/gdpr_helpers.py` — `GDPRView`, `GDPRButton`, `store_gdpr_acceptance`, `build_gdpr_text`
- **Flow**: Admin runs `/gdpr post` → embed posted and pinned in configured channel → members click "I Agree" → acceptance stored in `gdpr_acceptance` (scoped by `guild_id`)
- **Logging**: Accept button posts to that guild's `system.log_channel_id`. Confirmed `/delete_my_data` posts only to the home guild (`MAIN_GUILD_ID`) log channel (user mention + id; no payload of deleted data)
- **Dashboard**: `GET /api/dashboard/{guild_id}/gdpr` returns `{ acceptance_count }` (Railway DB)
- **Self-service erasure**: `/delete_my_data` in `cogs/delete_my_data.py` — two-step confirmation; Railway purge is `utils/gdpr_railway_purge.purge_railway_user_data()` (user-keyed rows including invites, engagement, verification tickets, and FAQ search logs when `user_id` is present; reminder `message` bodies; `alphapy_discord_links`; optional null of `archived_by` / `ticket_metrics.triggered_by` / `faq_entries.created_by`) + Supabase agent memory via `purge_agent_user_data()`. Innersync id is resolved before the Railway link row is deleted (lookup errors fail closed); a lookup or agent-memory error is returned to the user. Agent memory is cleared before sessions. Added Railway statements skip when the table or column is absent. `user_ai_preferences` opt-out rows are retained (default-enabled rows removed). Live erasure trigger is `/delete_my_data` only (no inbound `USER_DELETED` webhook).
- **AI opt-out**: `/ai_preferences` (`cogs/ai_preferences.py`, `utils/ai_preferences.py`, Alembic `028_user_ai_preferences`) — global per Discord user ID; verification vision and automod AI independently. Not applied by Railway `python3 bot.py`.

---

## 🧮 Agent: InviteTracker
- **Purpose**: Tracks Discord invites per user
- **Commands**: `/inviteleaderboard`, `/setinvites`, `/resetinvites`
- **GDPR**: `invite_tracker` rows for the requester are deleted by `/delete_my_data`

---

## ✅ Agent: Verification
- **Path**: `cogs/verification.py`, `cogs/configuration.py`
- **Purpose**: Lets guilds run their own payment verification: a public area plus a paid area gated by a "verified" role. Members submit a payment screenshot (for the guild’s products, events, or access); after AI or manual review they receive the verified role and access. This is **not** for verifying Alphapy premium—it is a premium **feature** of Alphapy that guilds can use for their own payment gating.
- **Flow**: Screenshot → (unless the member opted out of verification AI via `/ai_preferences`) vision JSON (`can_verify` / `needs_manual_review` / `payment_date`) → server-side recency check → auto-approve via `_resolve_verification` OR manual review embed with Approve/Reject buttons (`ManualReviewView`). Opt-out skips the Grok call and uses the same manual-review path and reviewer-role ping. All resolution paths go through `_resolve_verification`, which assigns roles, updates the DB (including `resolved_by_user_id`), sends a standardised log summary, and deletes the channel after 5 seconds.
- **Manual review**: When AI is uncertain, a `ManualReviewView` embed is posted with admin-only Approve (green) and Reject (red) buttons. Reject opens a modal (`RejectReasonModal`) for an optional reason shown to the user.
- **AI context**: Admins can configure `verification.ai_prompt_context` via `/verification set_ai_prompt_context` to tell the AI what a valid payment looks like for their community. This text is appended to the base vision prompt.
- **Payment recency**: The AI prompt includes today's date and the configured window. The AI must extract `payment_date` (YYYY-MM-DD) from the screenshot. A server-side check then validates the date independently — if older than the window, the submission is hard-rejected even if the AI said `can_verify: true`. If no date can be read and AI was confident, it is escalated to manual review. Default window: 35 days. Configurable per guild via `/verification set_max_payment_age <days>` (setting: `verification.max_payment_age_days`).
- **Proof types**: The AI classifies screenshots as `"payment"` (receipt with date) or `"subscription"` (account/billing page showing active status, next billing date — no payment date required). Date recency only applies to `"payment"` type.
- **Reviewer role**: When the AI triggers manual review, the configured `verification.reviewer_role_id` is tagged (`content=@role`) in the verification channel alongside the review embed. Falls back to no tag if not set. Configurable via `/verification set_reviewer_role`.
- **Identity check**: The Discord display name and username are injected into the AI prompt. The AI returns `identifier_match: "match" | "mismatch" | "not_visible"`. A `"mismatch"` (visible name/ID in screenshot doesn't match the Discord user) is a hard server-side reject. A `"not_visible"` escalates an otherwise-confident AI decision to manual review. The intro embed instructs users to ensure their name or account username is visible.
- **Key**: Conservative vision model, no screenshots stored; log summaries contain no payment details (user, outcome, resolver, timestamp only)
- **Premium**: Only guilds with an active Alphapy premium subscription can use verification (`guild_has_premium`). The member clicking Start verification does not need Alphapy premium—they are proving payment to the guild to get the verified role.
- **Enable gate**: `verification.enabled` (default true). When false, member verification start refuses with `MODULE_DISABLED_MSG`; admin `/verification` config commands stay available.
- **GDPR**: `/delete_my_data` deletes `verification_tickets` for the requester and nulls `resolved_by_user_id` when it is the requester.

---

## 📜 Agent: Onboarding
- **Path**: `cogs/onboarding.py` + reaction_roles + configuration
- **Purpose**: Configurable onboarding flow with rules, questions and personalization
- **Enable gate**: `onboarding.enabled` / `rules.enabled` where applicable (see `docs/configuration.md`); reaction-role rules respect `rules.enabled`
- **Helper**: `get_user_personalization()` for opt-in + preferred language
- **API**: Dashboard endpoints ready (`/api/dashboard/{guild_id}/onboarding/*`)

---

## 🧩 Agent: JoinRole
- **Path**: `cogs/join_roles.py`, `cogs/configuration.py`, `cogs/onboarding.py`, `cogs/verification.py`
- **Purpose**: Assign a temporary join role to new members on guild join
- **Behavior**:
  - On join: assigns `onboarding.join_role_id` when onboarding is enabled
  - On completion: removes the join role after onboarding completion (after assigning the completion role, if configured)
  - On verification: removes the join role after successful payment verification (after assigning the verified role)

---

## 🔄 Agent: UtilityAdmin
- **Commands**: `/clean`, `/sendto`, `/reload`, `/embed` (`cogs/slash_utils.py` — post a formatted embed to a channel)

---

## Agent: Status
- **Path**: `cogs/status.py`
- **Purpose**: General information and status commands
- **Commands**: `/version`, `/gptstatus`, `/innersync`, `/release` (owner only; optional `product` Alphapy|App, optional `version`), `/health`, `/commands`, `/command_stats`, `/help`

---

## 💡 Contextual FYI tips
- **Path**: `utils/fyi_tips.py`, `utils/discord_channels.py`
- **Purpose**: One-time context-sensitive tips on first events per guild (24h cooldown)
- **Enable gate**: `fyi.enabled` (default true)
- **Phase 1 live**: `first_guild_join`, `first_onboarding_done`, `first_config_wizard_complete`, `first_reminder`, `first_ticket`
- **Obfuscated channels**: `on_guild_join` skips obfuscated `system_channel` / `text_channels` when picking the first-join FYI target (`is_obfuscated_channel`, same helper as dashboard discord-meta)

---

## 🔄 Command sync (startup lifecycle)
- **Path**: `utils/lifecycle.py`, `utils/command_sync.py`, `bot.py`
- **Global sync**: Phase 4 in `setup_hook` (`safe_sync`, guild=None) when not on cooldown
- **Guild-only sync**: Deferred until gateway connect — `sync_guild_only_commands_for_all_guilds(sync_type="first_ready")` on first `on_ready`; `sync_type="reconnect"` after disconnect; `sync_type="guild_join"` on new guild
- **Diagnostics**: `on_interaction` in `bot.py` logs inbound interaction type, command name, user, and guild (ops only)

---

## 🌐 API Agent: FastAPI Dashboard Endpoint
- **Path**: `api.py`, `agents/http_routes.py`, `hermit_api.py`, `dashboard_guild_crud.py`
- **Purpose**: Exposes reminders, agent sessions, Hermit broker data, and realtime metrics for Mind/App/Core
- **API**: Dashboard guild CRUD for reminders / engagement / custom-commands lives in `dashboard_guild_crud.py` (`verify_dashboard_discord_admin`); control-panel proxies via `lib/alphapyDashboardProxy.ts` (Sprint 3b).
- **Discord meta**: `GET /api/dashboard/{guild_id}/discord-meta` — channels + assignable roles for pickers. Omits obfuscated channels the bot cannot view (`___hidden___` / `CHANNEL_OBFUSCATED`; Discord mandatory 16 Nov 2026). Filter helper: `utils/discord_channels.py` (`is_obfuscated_channel`).
- **Cache reload**: `POST /api/dashboard/{guild_id}/settings/invalidate-cache` after Dashboard Disable / settings writes
- **Snowflake JSON**: GET settings / automod settings return Discord snowflakes as **strings** (`_coerce_dashboard_setting_value`); unwraps legacy quoted JSONB encodings
- **Observability**: `GET /api/observability` includes `hermit_context` stats from `get_hermit_context_stats()`

---

## 📊 Agent: Telemetry Ingest Background Job
- **Path**: `api.py` (`_telemetry_ingest_loop()`), `agents/telemetry.py`
- **Purpose**: Periodic push of Alphapy metrics to Supabase for Mind dashboard; append aggregate `/agent` session counts to snapshot `notes`; expose same aggregates as optional `agent_sessions` on `GET /api/dashboard/metrics`
- **Interval**: 30-60s, subsystem='alphapy'

---

## 🛡️ Agent: AutoModeration
- **Path**: `cogs/automod.py`, `cogs/configuration.py`, `utils/automod_rules.py`, `utils/automod_logging.py`
- **Purpose**: Automated content moderation with configurable rules and actions
- **Triggers**: `on_message` → rule evaluation → action execution
- **Storage**: PostgreSQL (automod_rules, automod_actions, automod_logs, automod_stats, automod_user_history)
- **Rule Types**: 
  - Spam detection: frequency, duplicates, caps
  - Content filtering: bad words, links, mentions
  - Regex patterns (premium)
  - AI-powered analysis (premium, Grok integration); skipped when the member opts out via `/ai_preferences` (rule-based actions still run)
- **Actions**: Message deletion, warnings, mutes, timeouts (premium), bans (premium)
- **Premium Features**:
  - Advanced actions (timeout, ban)
  - Regex rule patterns
  - AI-powered content analysis with Grok (custom policies, confidence thresholds)
  - Analytics dashboard (scaffolding)
- **Configuration Commands** (`/automod`):
  - `status`, `show`, `toggle <true|false>`
  - `set_log_channel [#channel]` (leave empty to reset)
  - `add_spam_rule`, `add_badwords_rule`, `add_links_rule`, `add_mentions_rule`, `add_caps_rule`, `add_duplicate_rule`, `add_regex_rule`, `add_ai_rule`
  - `rules`, `edit_rule`, `delete_rule`, `set_rule_enabled <rule_id> <true|false>`
  - `set_severity` (rule priority management, 1-10)
  - `logs` (with filters: user_id, rule_id, action_type, days)
- **Status Command**: `/automod status`
- **Logging**: Violations logged to `automod_logs` and to the guild log channel (`automod.log_channel_id`). Discord embed **Rule** field shows the human-readable rule name (fallback `Rule #{id}`); footer includes `db #{rule_id}` for support. Message content sanitized via `safe_embed_text` (200 chars).
- **Integration**: Works with existing premium guard system, settings service, and operational logs
- **UX improvements**: Auto-mod action params now use fixed slash-command choices (Delete/Warn/Mute/Timeout/Ban), and `rule_id` fields support autocomplete for `delete_rule`, `set_rule_enabled`, `edit_rule`, `set_severity`, and `logs`
- **Caching**: `RuleProcessor.list_rules()` now has TTL-backed per-guild cache (separate from active-rules cache), and create/update/delete paths invalidate both caches immediately

---

## ⚡ Agent: Engagement
- **Decision (ballast P1):** Kept loaded — optional product module (challenges / weekly / badges / streaks / OG). Not cut with niche Grok cogs.
- **Path**: `cogs/engagement.py`, `utils/engagement_service.py`
- **Purpose**: Community engagement gamification module. Every feature is independently enabled per guild via `/engagement toggle`. All data is multi-guild scoped.
- **Features** (all off by default):
  - **Challenges** (`challenges_enabled`) — timed message-count contests per channel. Modes: `leaderboard` (most messages wins) or `random` (random draw). Rehydrates active challenges from DB on bot restart.
  - **Weekly Awards** (`weekly_enabled`) — indexes messages (`has_image`, `is_food`) and reactions via `on_message` / `on_raw_reaction_add`. Award categories are configurable per guild (JSON). Default awards: Motivator (non-food), Foodfluencer (food, only when food channels configured), Sharpshooter (images), Star (reactions). Triggered manually with `/weekly compute` or automatically via a scheduler.
  - **Weekly Awards announcement style**: single structured embed body (period + category blocks with winner mention, score, subtitle, optional message ID), matching the configured category order.
  - **Badges** (`badges_enabled`) — per-guild badge history. `/badge give` links a badge to an optional Discord role. Badge roles are configured via `/engagement set_badge_role`.
  - **Streaks** (`streaks_enabled`) — daily activity streak counter. Optional nickname suffix (`streaks_nicknames` setting): `Name | 🐣 day 3`, `🔥 week 2`, `👑 month 1`.
  - **OG Claims** (`og_enabled`) — reaction-based limited-spot claim system. Cap, message text, and badge role are all configurable. `/og setup` posts the claim message; `/og status` shows remaining spots.
- **Commands**:
  - `/challenge start|end|cancel|status|edit`
  - `/badge give|list`
  - `/og setup|status`
  - `/weekly compute`
  - `/engagement show|toggle|set_challenge_winner_role|set_weekly_channel|set_food_channels|set_weekly_awards|set_badge_role|set_og_cap|set_og_text|set_streaks_nicknames`
- **DB tables**: `engagement_badges`, `engagement_og_claims`, `engagement_og_setup`, `engagement_challenges`, `engagement_participants`, `engagement_weekly_messages`, `engagement_weekly_awards`, `engagement_weekly_results`, `engagement_streaks` (migration: `020_engagement_system`)
- **Settings scope**: `engagement.*` (all registered in `bot.py`)
- **Triggers**: `on_message` (challenge counts + weekly indexing + streaks), `on_raw_reaction_add` (weekly reactions + OG claims), `on_ready` (challenge rehydration + OG message ID cache)
- **Caching**: Feature toggles (`*_enabled`) and weekly food channels are cached with short TTLs in-process, with invalidation on `engagement.*` setting updates via global settings listener
- **Enable gate**: `engagement.enabled` master flag (default true) AND per-feature flags (`challenges_enabled`, etc.). Master false silences all engagement features; shared `MODULE_DISABLED_MSG` where applicable.
- **GDPR**: `/delete_my_data` deletes the requester's engagement rows (badges, OG claims, participation, weekly messages/results, streaks) and nulls `engagement_challenges.winner_id` when it is the requester.
---

## 💬 Agent: Custom Commands
- **Path**: `cogs/custom_commands.py`
- **Purpose**: Guild-defined automated message responses triggered by message patterns
- **Enable gate**: `custom_commands.enabled` (default true). When false, trigger evaluation is skipped / member surfaces refuse with `MODULE_DISABLED_MSG`.
- **Triggers**: `on_message` → trigger evaluation → response send + optional message delete
- **Storage**: PostgreSQL (`custom_commands` table)
- **Trigger types**: `exact`, `starts_with`, `contains`, `regex`
- **Response variables**: `{user}`, `{user.name}`, `{server}`, `{channel}`, `{uses}`, `{random:a|b|c}`
- **Caching**: Per-guild TTL cache (60 s) to avoid per-message DB hits; invalidated on add/edit/delete/toggle
- **Limits**: Max 50 commands per guild; trigger max 200 chars; response max 1900 chars; regex validated at creation
- **Management Commands** (`/cc`):
  - `add` — create a command (trigger type, pattern, response, options)
  - `edit` — edit trigger/response via Discord Modal
  - `delete` — delete with confirmation button
  - `list` — paginated list with status, type, trigger preview, use count
  - `view` — full detail embed for one command
  - `toggle` — enable / disable
- **Permissions**: All `/cc` commands require Administrator

---

## ⚖️ Agent: Legal Update Notifications
- **Path**: `webhooks/legal_update.py`, `.github/workflows/notify-legal-update.yml`
- **Purpose**: Automatically notify the main guild when Terms of Service or Privacy Policy documents change on main. A GitHub Action detects changes to `docs/terms-of-service.md` or `docs/privacy-policy.md`, extracts version dates, and fires `POST /webhooks/legal-update`.
- **Webhooks**:
  - `POST /webhooks/legal-update`: payload `documents` (array of `"tos"` / `"pp"`), `tos_version`, `pp_version`. Posts rich embeds in the configured channel. HMAC via `X-Webhook-Signature`; optional `LEGAL_UPDATE_WEBHOOK_SECRET`.
- **Dispatch**: Embeds are posted via `asyncio.run_coroutine_threadsafe` on the Discord bot event loop (same pattern as founder DMs). Failed sends return non-200 so GitHub Action `notify-legal-update.yml` fails: `503` bot not ready, `500` post failure, `504` 15s timeout.
- **Channel resolution**: uses `LEGAL_UPDATES_CHANNEL_ID` env var; falls back to `system.log_channel_id` for `MAIN_GUILD_ID`.
- **Config**: `LEGAL_UPDATE_WEBHOOK_SECRET`, `LEGAL_UPDATES_CHANNEL_ID` (see `docs/configuration.md`)

---

## 📔 Agent: App Reflections (Plaintext from Core)
- **Path**: `webhooks/app_reflections.py`, `webhooks/revoke_reflection.py`, `utils/app_reflection_purge.py`, `reflection_revoke_api.py`, `webhooks/reflection_payload.py`, `gpt/context_loader.py`
- **Purpose**: Receive plaintext reflections from App via Core-API webhook; store in `app_reflections`; use in `/growthcheckin` and **`/agent` reflection skill** (`journal_sync`). Not used for ticket "Suggest reply" (privacy: reflections stay out of admin-only, ephemeral ticket actions).
- **Storage**: Railway `app_reflections` (`user_id` Discord snowflake, `reflection_id`, `plaintext_content` JSONB). No embeddings and no Discord message copies of the share payload.
- **Data flow**: User opts in per reflection in App → App decrypts client-side → Core logs `reflection_alphapy_consent` → Core POSTs signed webhook → Alphapy upserts `app_reflections`. Alphapy never receives or decrypts encrypted vault content.
- **Revoke / delete**: Hard-delete by `reflection_id` (identity optional; `count` is rows deleted and may be more than one). HMAC `POST /webhooks/revoke-reflection` plus service `POST /api/reflections/revoke` (`X-API-Key` = `API_KEY`). After delete, Alphapy reads back `count(*)` for that `reflection_id` and the **service** endpoint returns `{ status, count, remaining, tier2_purged }` (`remaining > 0` → HTTP 500; `remaining == 0` with `count == 0` is idempotent). The HMAC webhook returns only `{ status, count }` and is not leftover-row proof. Tier-2 Patterns insights are dropped only when `purge_patterns` is set (journal delete) or when there is no active `reflection_patterns_consent` row. Alphapy-share revoke / unlink / bot-sharing off must leave Patterns alone. Core/App must await the service revoke after revoke-share or journal delete — consent-row edits on Supabase do not cascade to Railway. `purge_app_reflection_copy()` may also forward revoke to `{DASHBOARD_BASE_URL}` with `GDPR_WEBHOOK_SECRET` (`utils.dashboard_webhooks.forward_revoke_reflection`).
- **Webhooks**:
  - `POST /webhooks/app-reflections`: payload `user_id` (Discord snowflake int), `reflection_id`, `plaintext_content` (JSON object). Upsert into `app_reflections`. HMAC via `X-Webhook-Signature`; secret `APP_REFLECTIONS_WEBHOOK_SECRET`.
  - `POST /webhooks/revoke-reflection`: payload `reflection_id` (required), `user_id` (optional), `purge_patterns` (optional, default false). DELETE from `app_reflections`. Same signature pattern.
- **Integration**: `load_agent_reflection_context()` gates on active `reflection_alphapy_consent`; only matching `app_reflections` / `reflections_shared` rows are loaded. `/growthcheckin` uses `load_user_reflections()` with the same consent gate for App-sourced data. Consent gating hides orphans from Grok; it does **not** erase the Railway row.

---

## Security: webhook secrets in production

Every inbound webhook endpoint uses HMAC-SHA256 validation. When `APP_ENV=production` or `STRICT_SECURITY_MODE=1`, a missing `*_WEBHOOK_SECRET` causes the endpoint to return `HTTP 503` immediately — it does not execute. All of the following are **required in production** (not optional):

| Env var | Webhook |
|---|---|
| `PREMIUM_INVALIDATE_WEBHOOK_SECRET` | Premium invalidation |
| `APP_REFLECTIONS_WEBHOOK_SECRET` | Reflection sync |
| `DISCORD_LINK_WEBHOOK_SECRET` | Discord identity link/unlink |
| `FOUNDER_WEBHOOK_SECRET` | Founder welcome DM |
| `LEGAL_UPDATE_WEBHOOK_SECRET` | Legal document change notifications |

See `docs/SECURITY.md § Webhook HMAC validation` for details.

## Supabase Data API: explicit grants for new tables (from 2026-10-30)

`utils/supabase_client.py` reads and writes Supabase through PostgREST (`/rest/v1/{table}`) with the service-role key. From 2026-10-30 Supabase no longer auto-grants `service_role` (or `anon` / `authenticated`) on **new** tables in `public` ([discussion #45329](https://github.com/orgs/supabase/discussions/45329)). Any new Supabase table alphapy reads or writes must get, in the migration that creates it (Innersync_Core `supabase/`, see its `supabase/README.md` Pattern A):

```sql
grant select, insert, update, delete on table public.my_table to service_role;
```

Without it every call returns `42501 permission denied`, even with the service-role key. Existing tables are unaffected. Railway Postgres (`app_reflections`, Alembic) uses a direct connection and is not affected.

## Shared References
- **Embed styling**: see `EMBEDS.md`
- **Database pools, command tracking & infra**: see `ARCHITECTURE.md`
- **Auto-moderation implementation details**: see `changelog.md` (latest release notes)

<!-- gitnexus:start -->
# GitNexus — Code Intelligence

This project is indexed by GitNexus as **alphapy** (3541 symbols, 12543 relationships, 300 execution flows). Use the GitNexus MCP tools to understand code, assess impact, and navigate safely.

> If any GitNexus tool warns the index is stale, run `npx gitnexus analyze` in terminal first.

## Always Do

- **MUST run impact analysis before editing any symbol.** Before modifying a function, class, or method, run `gitnexus_impact({target: "symbolName", direction: "upstream"})` and report the blast radius (direct callers, affected processes, risk level) to the user.
- **MUST run `gitnexus_detect_changes()` before committing** to verify your changes only affect expected symbols and execution flows.
- **MUST warn the user** if impact analysis returns HIGH or CRITICAL risk before proceeding with edits.
- When exploring unfamiliar code, use `gitnexus_query({query: "concept"})` to find execution flows instead of grepping. It returns process-grouped results ranked by relevance.
- When you need full context on a specific symbol — callers, callees, which execution flows it participates in — use `gitnexus_context({name: "symbolName"})`.

## When Debugging

1. `gitnexus_query({query: "<error or symptom>"})` — find execution flows related to the issue
2. `gitnexus_context({name: "<suspect function>"})` — see all callers, callees, and process participation
3. `READ gitnexus://repo/alphapy/process/{processName}` — trace the full execution flow step by step
4. For regressions: `gitnexus_detect_changes({scope: "compare", base_ref: "main"})` — see what your branch changed

## When Refactoring

- **Renaming**: MUST use `gitnexus_rename({symbol_name: "old", new_name: "new", dry_run: true})` first. Review the preview — graph edits are safe, text_search edits need manual review. Then run with `dry_run: false`.
- **Extracting/Splitting**: MUST run `gitnexus_context({name: "target"})` to see all incoming/outgoing refs, then `gitnexus_impact({target: "target", direction: "upstream"})` to find all external callers before moving code.
- After any refactor: run `gitnexus_detect_changes({scope: "all"})` to verify only expected files changed.

## Never Do

- NEVER edit a function, class, or method without first running `gitnexus_impact` on it.
- NEVER ignore HIGH or CRITICAL risk warnings from impact analysis.
- NEVER rename symbols with find-and-replace — use `gitnexus_rename` which understands the call graph.
- NEVER commit changes without running `gitnexus_detect_changes()` to check affected scope.

## Tools Quick Reference

| Tool | When to use | Command |
|------|-------------|---------|
| `query` | Find code by concept | `gitnexus_query({query: "auth validation"})` |
| `context` | 360-degree view of one symbol | `gitnexus_context({name: "validateUser"})` |
| `impact` | Blast radius before editing | `gitnexus_impact({target: "X", direction: "upstream"})` |
| `detect_changes` | Pre-commit scope check | `gitnexus_detect_changes({scope: "staged"})` |
| `rename` | Safe multi-file rename | `gitnexus_rename({symbol_name: "old", new_name: "new", dry_run: true})` |
| `cypher` | Custom graph queries | `gitnexus_cypher({query: "MATCH ..."})` |

## Impact Risk Levels

| Depth | Meaning | Action |
|-------|---------|--------|
| d=1 | WILL BREAK — direct callers/importers | MUST update these |
| d=2 | LIKELY AFFECTED — indirect deps | Should test |
| d=3 | MAY NEED TESTING — transitive | Test if critical path |

## Resources

| Resource | Use for |
|----------|---------|
| `gitnexus://repo/alphapy/context` | Codebase overview, check index freshness |
| `gitnexus://repo/alphapy/clusters` | All functional areas |
| `gitnexus://repo/alphapy/processes` | All execution flows |
| `gitnexus://repo/alphapy/process/{name}` | Step-by-step execution trace |

## Self-Check Before Finishing

Before completing any code modification task, verify:
1. `gitnexus_impact` was run for all modified symbols
2. No HIGH/CRITICAL risk warnings were ignored
3. `gitnexus_detect_changes()` confirms changes match expected scope
4. All d=1 (WILL BREAK) dependents were updated

## Keeping the Index Fresh

After committing code changes, the GitNexus index becomes stale. Re-run analyze to update it:

```bash
npx gitnexus analyze
```

If the index previously included embeddings, preserve them by adding `--embeddings`:

```bash
npx gitnexus analyze --embeddings
```

To check whether embeddings exist, inspect `.gitnexus/meta.json` — the `stats.embeddings` field shows the count (0 means no embeddings). **Running analyze without `--embeddings` will delete any previously generated embeddings.**

> Claude Code users: A PostToolUse hook handles this automatically after `git commit` and `git merge`.

## CLI

| Task | Read this skill file |
|------|---------------------|
| Understand architecture / "How does X work?" | `.claude/skills/gitnexus/gitnexus-exploring/SKILL.md` |
| Blast radius / "What breaks if I change X?" | `.claude/skills/gitnexus/gitnexus-impact-analysis/SKILL.md` |
| Trace bugs / "Why is X failing?" | `.claude/skills/gitnexus/gitnexus-debugging/SKILL.md` |
| Rename / extract / split / refactor | `.claude/skills/gitnexus/gitnexus-refactoring/SKILL.md` |
| Tools, resources, schema reference | `.claude/skills/gitnexus/gitnexus-guide/SKILL.md` |
| Index, status, clean, wiki CLI commands | `.claude/skills/gitnexus/gitnexus-cli/SKILL.md` |

<!-- gitnexus:end -->
