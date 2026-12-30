---
title: Configuration
description: Multi-guild setup and settings for Alphapy.
---

# Multi-Guild Configuration Guide

This document explains how to configure the Innersync • Alphapy bot for each Discord server (guild) where it's added.

## Important: Multi-Guild Architecture

**The bot is completely multi-guild capable.** Each server must be configured independently - there are no automatic fallbacks to hardcoded values. Every channel, role, and setting must be explicitly configured per server.

## First-Time Setup (Required for each new server)

**Quick start:** Use **`/config start`** for an interactive setup. The bot will ask for each important setting (log channel, rules and onboarding channel, embed watcher, invites, GDPR, ticket category, staff role); you choose a channel or role from the dropdown or click **Skip**. All prompts are in English.

Alternatively, run the following commands in order:

### 1. System Configuration
```bash
/system set_log_channel #logs
/system set_rules_channel #rules
```

### 2. Feature-Specific Configuration

#### Embed Watcher (Auto-Reminders)
```bash
/embedwatcher set_announcements #announcements
```

#### Invite Tracker
```bash
/invites set_channel #invites
```

#### GDPR Compliance
```bash
/gdpr set_channel #gdpr
```

#### Ticket System
```bash
/ticketbot set_category [category]
/ticketbot set_staff_role @Staff
/ticketbot set_escalation_role @Moderators
/ticketbot set_idle_ping_staff on
```

#### Verification (AI-assisted payment checks)
```bash
/verification set_category [category]
/verification set_verified_role @Verified

# Optional: override vision model
/verification set_vision_model grok-4

# Optional: tell the AI what valid payments look like
/verification set_ai_prompt_context "Valid payments come from Stripe for the membership."
```

### 3. Optional Settings

#### Reminders
```bash
/reminders set_everyone true
/reminders set_default_channel #general
```

#### Grok / AI Settings
```bash
/gpt set_model grok-3
/gpt set_temperature 0.7
```

#### Engagement
```bash
# Enable the features you want
/engagement toggle challenges true
/engagement toggle weekly true
/engagement set_weekly_channel #awards
/engagement set_challenge_winner_role @Champion
```

## Configuration Commands Reference

> Each feature area has its own top-level command group. All commands require Administrator and are guild-specific.

```
/config scopes    — List all registered setting scopes
/config start     — Interactive setup wizard
/<scope> show     — Show current settings for that scope
```

### System — `/system`
```
/system show
/system set_log_channel [#channel]
/system set_rules_channel [#channel]
/system set_log_level [verbose|normal|critical]
```

### Embed Watcher — `/embedwatcher`
```
/embedwatcher show
/embedwatcher set_announcements [#channel]
/embedwatcher set_offset [minutes]
/embedwatcher set_non_embed [true|false]
/embedwatcher set_process_bot_messages [true|false]
```

Failed-parse logs use `embedwatcher.failed_parse_log_channel_id` (Dashboard Embed Watcher only — no slash command). Unset/`0` falls back to `system.log_channel_id`.

Dashboard-only `embedwatcher.gpt_fallback_enabled` (default on) enables LLM fallback parsing when structured parsing fails (`cogs/embed_watcher.py`). There is no slash command for this key. Sent auto-reminders include the origin message flyer (any embed or image attachment on that message) for every guild.

### Reminders — `/reminders`
```
/reminders show
/reminders toggle <true|false>
/reminders set_default_channel [#channel]
/reminders set_everyone <true|false>
```

### TicketBot — `/ticketbot`
```
/ticketbot show
/ticketbot set_category [#category]
/ticketbot set_staff_role [@role]
/ticketbot set_escalation_role [@role]
/ticketbot set_idle_ping_staff <on|off>
```

Guild setting keys (Dashboard/API; only `idle_ping_staff` has a slash setter):

- `ticketbot.enabled` (bool, default on) — module gate
- `ticketbot.idle_days_threshold` (int, default `5`, min `1`, max `30`) — idle reminder after this many elapsed days from `support_tickets.updated_at`
- `ticketbot.auto_close_days_threshold` (int, default `14`, min `1`, max `90`) — auto-close after this many idle days
- `ticketbot.idle_ping_staff` (bool, default on) — ping the support role on idle reminders; creator is always mentioned

### Grok / AI — `/gpt`
```
/gpt show
/gpt set_model [model-name]
/gpt set_temperature [0.0–2.0]
```

### Invites — `/invites`
```
/invites show
/invites toggle <true|false>
/invites set_channel [#channel]
/invites set_template <variant> [template]
```
Variant is `with inviter` or `without inviter` (dropdown).

### GDPR — `/gdpr`
```
/gdpr show
/gdpr toggle <true|false>
/gdpr set_channel [#channel]
/gdpr set_acceptance_role [@role]
/gdpr post
```

### Growth — `/growth`
```
/growth set_channel [#channel]   — omit to clear; share option disappears from /growthcheckin
```

### Onboarding — `/onboarding`
```
/onboarding show
/onboarding toggle <true|false>
/onboarding set_mode <mode>
/onboarding add_question <step> <question> [type] [required]
/onboarding delete_question <step>
/onboarding reset_questions
/onboarding add_rule <order> <title> <description> [thumbnail_url] [image_url]
/onboarding delete_rule <order>
/onboarding reset_rules
/onboarding set_role [@role]
/onboarding set_join_role [@role]
/onboarding panel_post [#channel]
/onboarding reorder
```

**Onboarding modes:**
- **Disabled** — No onboarding
- **Rules Only** — Role assigned when rules are accepted
- **Rules + Questions** — Role assigned after all questions and personalization steps
- **Questions Only** — Role assigned after all questions and personalization steps

When questions are used, users also complete two fixed personalization steps: opt-in for personalized reminders and preferred language (`personalized_opt_in`, `preferred_language` in `onboarding.responses`).

Rules support optional images: `thumbnail_url` (shown right) and `image_url` (shown at bottom).

### FYI — `/fyi`
```
/fyi reset <key>   — Clear the flag so the next trigger will resend the tip
/fyi send <key>    — Force-send the tip to the log channel now
```
Key chosen from a dropdown (e.g. `first_onboarding_done`, `first_guild_join`).

### Verification — `/verification`
```
/verification show
/verification set_verified_role [@role]
/verification set_category [#category]
/verification set_vision_model [model]
/verification set_ai_prompt_context [text]
/verification set_reviewer_role [@role]
/verification set_max_payment_age [days]
/verification set_reference_image <image attachment>
/verification reset_reference_image
```

**Notes:**
- `set_vision_model` — specific vision-capable model (e.g. `grok-4`); defaults to `LLM_PROVIDER` model if unset.
- `set_ai_prompt_context` — extra context appended to every AI screenshot review (max 1000 chars). Describe what a valid payment looks like for your community.
- `set_reference_image` — the bot stores the image in the log channel for URL persistence across restarts. The AI compares user screenshots against it. Clear with `reset_reference_image`.

### Auto-moderation — `/automod`
```
/automod status
/automod show
/automod toggle <true|false>
/automod set_log_channel [#channel]
/automod rules
/automod add_spam_rule <name> [max_messages] [window_seconds] [action]
/automod add_badwords_rule <name> <words> [action]
/automod add_links_rule <name> [allow_links] [whitelist] [blacklist] [action]
/automod add_mentions_rule <name> [max_mentions] [action]
/automod add_caps_rule <name> [min_length] [max_ratio] [action]
/automod add_duplicate_rule <name> [max_duplicates] [action]
/automod add_regex_rule <name> <patterns> [action]    — premium
/automod add_ai_rule <name> <policy> [action] [threshold]  — premium (policy required; threshold 0.5–1.0, default 0.7)
/automod edit_rule <rule_id> [fields...]
/automod delete_rule <rule_id>
/automod set_rule_enabled <rule_id> <true|false>
/automod set_severity <rule_id> <1–10>
/automod logs [limit] [user_id] [rule_id] [action] [days]
```

`automod.warn_message` (Dashboard/API; default `⚠️ Your message violates server rules.`) is the guild warning text used when a rule action is `warn`. There is no slash setter.

### Alphapy agents — `/config agents`

Requires `ALPHAPY_AGENTS_ENABLED=true` on the deployment (Railway env). Per-guild toggle:

```
/config agents show
/config agents toggle <true|false>
```

When enabled, linked members can use `/agent list`, `/agent start`, `/agent continue`, `/agent end`, `/agent status`, and `/agent nudges enable|disable`.

Check-in DMs are **opt-in** (`agent_prefs.agent_nudges_enabled`, default off). Members toggle them with `/agent nudges` or in Innersync App → Settings → Alphapy → Check-ins. The hourly loop sends at most one fixed English invite per Europe/Brussels calendar day at 20:00 local; it does not include journal text.

Learning prefs live on App `/dashboard/agent` (not Settings → Alphapy):

| Pref | Default | Effect |
|------|---------|--------|
| `agent_writeback_enabled` | off | `/agent end` may distill Patterns from the session transcript without shared reflections |
| `learn_from_patterns` | — | Inject Tier-2 insight labels into `/agent` prompts (`agents/pattern_loader.py`) |
| `learn_from_shared` | — | Legacy fallback for pattern context; still requires active consent + journal |

### Module enable contract (`{scope}.enabled`)

Dashboard **Disable** and Discord gates share one flag per module (default **true**, except `agents.enabled` default **false**):

| Scope | Silences when false |
|---|---|
| `growth` | `/growthcheckin`, `/growthhistory` |
| `verification` | Start panel + screenshot flow + review buttons |
| `ticketbot` | Member ticket create/claim/close + idle loop (Dashboard **Support** uses the same flag) |
| `embedwatcher` | Auto-reminder create from announcements |
| `custom_commands` | Message trigger replies |
| `gpt` | `/learn_topic` |
| `faq` | `/faq *` |
| `rules` | RuleAcceptanceView body (questions-only path still works) |
| `fyi` | Contextual FYI tip posts |
| `engagement` | Master AND with per-feature `*_enabled` flags |
| `reminders` / `automod` / `onboarding` / `invites` / `gdpr` / `agents` | Existing gates |

Admin config / panel-post commands stay available so operators can re-enable.

Dashboard writes `bot_settings` directly (and optionally calls
`POST /api/dashboard/{guild_id}/settings/invalidate-cache`). The bot also
refreshes guild settings via `SettingsService.ensure_fresh` / `reload_guild`
on module gates (`is_module_enabled_async`) so Disable takes effect without
restart. Refresh failure fails closed (module treated as disabled).

Optional env vars:

```
ALPHAPY_AGENTS_MEMORY_BACKEND=supabase   # default; uses Supabase agent_sessions + agent_memory
ALPHAPY_AGENTS_MEMORY_BACKEND=memory     # in-process only (local dev)
```

### Engagement — `/engagement`
```
/engagement show
/engagement toggle <feature> <true|false>
/engagement set_challenge_winner_role [@role]
/engagement set_weekly_channel [#channel]
/engagement set_food_channels [ids]
/engagement set_weekly_awards <json>
/engagement set_badge_role <badge_key> [@role]
/engagement set_og_cap <number>
/engagement set_og_text [text]
/engagement set_streaks_nicknames <true|false>
```

Features for `toggle`: `challenges`, `weekly`, `badges`, `streaks`, `og_claims`.

Badge keys for `set_badge_role`: `winner`, `og`, `motivator`, `foodfluencer`, `sharpshooter`, `star`.

`set_weekly_awards` accepts a JSON list of award category objects:
```json
[
  {"key": "motivator", "label": "📣 Motivator", "subtitle": "Most non-food messages", "filter": "non_food"},
  {"key": "star",      "label": "⭐ Star",       "subtitle": "Most reactions on a photo", "filter": "reactions"}
]
```
Filters: `non_food`, `food`, `image`, `reactions`. Defaults to 4 awards (Motivator, Foodfluencer, Sharpshooter, Star) if not configured (Foodfluencer only included when food channels are set).

## Template Placeholders

For invite templates, you can use:
- `{member}` - Mention the new member
- `{member_name}` - Name of the new member
- `{inviter}` - Mention the inviter
- `{inviter_name}` - Name of the inviter
- `{count}` - Total invite count

Example:
```
/invites set_template "with" "{member} joined! {inviter} now has {count} invites."
```

## Troubleshooting

### "Channel not configured" errors
- Run the setup commands above for your server
- Check `/system show` to verify settings

### Bot not responding to embeds/announcements
- Verify `/embedwatcher set_announcements` is set to the correct channel
- Ensure bot has read permissions in that channel

## Environment Variables

The following environment variables are required/optional for bot operation:

### Required
- `BOT_TOKEN`: Discord bot token
- `DATABASE_URL`: PostgreSQL connection string (Railway bot hot path — not a Supabase URL)

### Optional - Home guild & telemetry
- `MAIN_GUILD_ID`: Home Innersync Discord guild. Used for `/link` and `/delete_my_data` log posts, legal-update fallback channel, and default guild filter on some API metrics. `0` or unset = no home-guild filter.
- `OWNER_IDS`: Comma-separated Discord user snowflakes for bot owners (`requires_owner()`, `/release`, etc.). Empty list when unset — no hardcoded fallback IDs.
- `ADMIN_ROLE_ID`: Comma-separated Discord role snowflakes treated as admin roles in `utils/guild_admin.py` / `utils/checks_interaction.py`. Empty list when unset.
- `TELEMETRY_INGEST_INTERVAL`: Seconds between Alphapy → Supabase telemetry snapshot pushes (default: `45`).

### Optional - Local testing (separate dev bot)
- `BOT_TOKEN_TEST`: Discord token for a separate test/dev bot. Used only when `USE_TEST_BOT=1`.
- `USE_TEST_BOT`: Set to `1` (or any non-empty value) to run the bot with `BOT_TOKEN_TEST` instead of `BOT_TOKEN`. Use this for local testing without touching the production bot.

### Optional - API & Authentication
- `API_KEY`: Internal API key for API endpoints
- `SUPABASE_URL`: Supabase project URL
- `SUPABASE_ANON_KEY`: Supabase anonymous key
- `SUPABASE_SERVICE_ROLE_KEY`: Supabase service role key
- `APP_ENV`: Runtime environment (`development` by default). Use `production` on production deployments.
- `STRICT_SECURITY_MODE`: Set to `1` to enforce production hardening checks at startup (`APP_ENV=production` required). Startup fails when auth and webhook secret requirements are not met.
- `ALLOWED_ORIGINS`: Comma-separated CORS origins. If omitted, defaults to trusted application origins from config.

### Optional - AI/LLM
- `GROK_API_KEY`: Grok API key (or `OPENAI_API_KEY` for OpenAI)
- `LLM_PROVIDER`: "grok" or "openai" (default: "grok")

When users see calm “temporarily unavailable” copy from Grok-powered commands, operators should check `/gptstatus` for `last_failure_kind` (`offline` vs `rate_limited`) and detail. Taxonomy lives in `gpt/errors.py`.

### Optional - Outbound dashboard webhooks (Alphapy → Alphapy-Dashboard)
- `DASHBOARD_BASE_URL`: Base URL of the bot control panel (e.g. `https://dashboard.alphapy.innersync.tech`). When unset, outbound forwards are no-ops.
- `REFLECTION_WEBHOOK_SECRET`: HMAC secret for forwarding reflection upsert events to `{DASHBOARD_BASE_URL}/api/webhooks/*` (`utils/dashboard_webhooks.py`).
- `GDPR_WEBHOOK_SECRET`: HMAC secret for revoke-reflection / related GDPR forwards to the dashboard.

### Optional - Core API (telemetry / operational events)
- `CORE_API_URL`: Base URL of the Core API for centralised telemetry and operational event ingress. When set, operational events and telemetry are sent to Core instead of directly to Supabase.
- `ALPHAPY_SERVICE_KEY`: Service key for authenticating with the Core API (`X-API-Key`), including premium verify, Discord link session, and bot profile endpoints.
- `CORE_DISCORD_LINK_SESSION_PATH`: Optional override for the POST path used to start a Discord link session (default: `/integrations/discord/link-session`).
- `CORE_DISCORD_BOT_PROFILE_PATH`: Optional override for the GET path used to fetch a profile for a Discord user (default: `/integrations/discord/bot-profile`).
- `HERMIT_CONTEXT_ENABLED`: Enable Core-mediated Hermit strategic context injection in GPT system prompts (`false` by default; recommended to enable only for pilot users first).
- `HERMIT_CONTEXT_TTL_SECONDS`: In-memory cache TTL for Hermit context fetches (default: `1800`).
- `HERMIT_CONTEXT_TIMEOUT_SECONDS`: Request timeout (seconds) for Core Hermit context calls (default: `2.0`).
- `CORE_HERMIT_CONTEXT_PATH`: Optional override for the Core endpoint path (default: `/integrations/hermit/strategic-context`).
- `HERMIT_STRATEGY_PACKET_ENABLED`: When `true`, inject structured `strategy_packet` JSON from Core into GPT system prompts (pilot; requires Core + Hermit push).
- `HERMIT_EVENTS_ENABLED`: When `true` (default), emit lightweight events to Core `POST /integrations/hermit/events` (e.g. after `/growthcheckin`, Discord link complete).
- `HERMIT_EVENTS_WEBHOOK_SECRET`: Optional HMAC secret for outbound Core `POST /integrations/hermit/events`. Falls back only to `HERMIT_PUSH_WEBHOOK_SECRET`. There is **no** fallback to `APP_REFLECTIONS_WEBHOOK_SECRET` / a shared inbound webhook secret. If both Hermit secrets are empty, events still send with `X-API-Key` and the HMAC header is omitted.
- `ALPHAPY_AGENTS_ENABLED`: Enable multi-user `/agent` commands (`false` by default).
- `ALPHAPY_AGENTS_MEMORY_BACKEND`: `supabase` (default, persistent sessions via Supabase) or `memory` (in-process, dev/tests).
- `ALPHAPY_MEMORY_GRAPH_PUSH`: When `1`/`true`, push Tier-2 insight labels to Core Memory Vault graph on `/agent end`. Default: enabled whenever `CORE_API_URL` and `ALPHAPY_SERVICE_KEY` are set; set `0` to disable in local tests.
- `INNERSYNC_APP_URL`: Public App origin for agent DM deep-links (default: `APP_BASE_URL`, usually `https://app.innersync.tech`). Used by Phase 5A nudges and agent UI helpers as `{origin}/dashboard/agent`.

### Optional - Innersync identity (Discord link webhook)
- `DISCORD_LINK_WEBHOOK_SECRET`: Secret for HMAC validation of `POST /webhooks/discord-link`. Falls back to `APP_REFLECTIONS_WEBHOOK_SECRET`. (`WEBHOOK_SECRET` is not loaded in `config.py` — do not rely on it.)

### Optional - Premium tier
- `PREMIUM_CHECKOUT_URL`: Checkout page URL for the "Get Premium" button in `/premium`. If unset, buttons are disabled.
- `PREMIUM_CACHE_TTL_SECONDS`: TTL in seconds for the in-memory premium cache (default: 300). See [Premium](../premium/) for guard behaviour and Core-API contract.
- `CORE_API_PAYMENTS_TOKEN`: Value of `INNERSYNC_CORE_PAYMENTS_TOKEN` from Core-API. Required for early bird availability checks (`POST /billing/early-bird/validate`). If unset, the embed assumes early bird is available (fail-open).
- `EARLY_BIRD_CODE`: Early bird redemption code to validate against (default: `EARLYBIRD50`).
- `EARLY_BIRD_TOTAL_SPOTS`: Total early bird spots shown in the embed text (default: `50`).
- `PRICE_MONTHLY`: Monthly plan price label in the embed (default: `€4.99`).
- `PRICE_YEARLY_EARLY_BIRD`: Annual plan early bird price label (default: `€29`).
- `PRICE_YEARLY_REGULAR`: Annual plan regular price label, shown after early bird sells out (default: `€59.99`).
- `PRICE_LIFETIME_EARLY_BIRD`: Lifetime plan early bird price label (default: `€49`).
- `PRICE_LIFETIME_REGULAR`: Lifetime plan regular price label, shown after early bird sells out (default: `€99.99`).

### Optional - App reflections (Core-API webhooks)
- `APP_REFLECTIONS_WEBHOOK_SECRET`: Secret for HMAC validation of `POST /webhooks/app-reflections` and `POST /webhooks/revoke-reflection`. Set this env var explicitly; there is no shared fallback.
- `API_KEY`: Also authenticates `POST /api/reflections/revoke` (Core/App should await this after revoke-share or journal delete so a dropped HMAC webhook cannot leave Railway plaintext).

### Optional - Premium / Founder webhooks (Core → Alphapy)
- `PREMIUM_INVALIDATE_WEBHOOK_SECRET`: Secret for `POST /webhooks/premium-invalidate` (cache invalidation on subscription change). Falls back to `APP_REFLECTIONS_WEBHOOK_SECRET`.
- `FOUNDER_WEBHOOK_SECRET`: Secret for `POST /webhooks/founder` (founder welcome DM). Falls back to `APP_REFLECTIONS_WEBHOOK_SECRET`.

### Optional - Legal update notifications
- `LEGAL_UPDATE_WEBHOOK_SECRET`: Secret for `POST /webhooks/legal-update` (GitHub Action notifies on PP/ToS change). Falls back to `APP_REFLECTIONS_WEBHOOK_SECRET`.
- `LEGAL_UPDATES_CHANNEL_ID`: Channel ID in the main guild where legal update embeds are posted. Falls back to `system.log_channel_id` for `MAIN_GUILD_ID` if unset.

### Optional - Reminder quotas and image rate limits
- Free-tier active reminder cap is `REMINDER_LIMIT` in `utils/premium_tiers.py` (free: **10**; premium tiers unlimited). Enforced for Discord (`cogs/reminders.py`) and dashboard create (`utils/reminder_quota.py`). Completed one-offs (`reminders.completed`) are excluded from the count.
- `IMAGE_REMINDER_RATE_LIMIT_WINDOW`: Sliding window in seconds for image reminder attaches (default: `3600`). Hard cap is **3** attaches per user+guild per window (`utils/image_reminder_rate_limit.py`).
- `IMAGE_REMINDER_RATE_LIMIT_COUNT`: Max retained timestamps per user+guild key (default: `100`; retention only — enforcement uses the hard cap of 3).

### Optional - API observability and idempotency
- `GET /api/observability` (internal endpoint; requires `X-Api-Key`) returns a **60-second** in-process rolling window (`OBS_WINDOW_SECONDS`) of API and webhook traffic: `requests` (= in-window sample count), `sample_count`, `window_seconds`, success-rate, and latency percentiles. `p50` needs ≥5 samples (`MIN_P50_SAMPLES`); `p95`/`p99` need ≥20 (`MIN_P95_SAMPLES`). Probe paths (`/api/health`, `/api/observability`, `/api/metrics`, `/status`, `/health`) are excluded from the sample window (`_OBS_SKIP_PATHS`).
- Write endpoints under `/api/reminders` support `Idempotency-Key` header to prevent duplicate writes during client retries (cached for 10 minutes).

### Optional - GitHub
- `GITHUB_REPO`: Alphapy GitHub slug for `/release` (default `Innersync-tech/alphapy` when unset). Does not affect App.
- `GITHUB_TOKEN`: Token for the GitHub Releases API. Optional for public Alphapy (avoids rate limits; `/release` still falls back to local `changelog.md`). **Required** for `/release product:App` because `Innersync-tech/innersync-dashboard` is private — use a PAT with `contents:read` (classic: `repo`). Owner-only `/release` distinguishes unset vs 401 (invalid/expired) vs 403 (wrong scope / no repo access); GitHub response bodies are not shown.

### Railway deployment (IaC)

Production is declared in `.railway/railway.ts` (`partial = "alphapy"`): Dockerfile builder (`dockerfilePath: /Dockerfile`), start `python3 bot.py`, healthcheck `GET /api/health`, domain `alphapy.innersync.tech` on port `8000`. Apply with Railway CaC (`railway config plan` / `railway config apply`). The paused `alphapy-dev` service is **not** declared here so apply does not redeploy it. Legacy `railway.json` was removed; this file is the operator source of truth for the production service shape.

New Core/Supabase tables that Alphapy reads or writes via PostgREST must `grant select, insert, update, delete … to service_role` in the Core migration (from 2026-10-30 Supabase no longer auto-grants). See `AGENTS.md` § Supabase Data API. Railway Alembic tables (`DATABASE_URL`) are not affected.

### Docs publishing (docs.innersync.tech)

Canonical public site is **Mintlify** (`Innersync-tech/mintlify-docs`). This repo’s `docs/` is pulled into `synced/alphapy/` by mintlify-docs `pull-alphapy-docs.yml` (hourly or `workflow_dispatch`). Push to `docs/**` on `main` also fail-open dispatches that sync (`sync-docs-to-mintlify.yml`). Optional GitHub secret `DOCS_SYNC_TOKEN`: PAT with Actions write on mintlify-docs. Starlight `Innersync-tech/docs` is archived — do not treat it as SoT.

## Migration Notes

If upgrading from single-guild to multi-guild:
1. All old config.py values are now deprecated
2. Each server needs fresh `/config` setup
3. No automatic migration of old settings
4. Bot automatically detects all joined servers