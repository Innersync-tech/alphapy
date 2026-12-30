# Alphapy Discord Bot

Modular Discord bot for conscious communities: server tools, AI coaching, knowledge search, tickets, and reminders.

---

## Overview

Alphapy powers the **Innersync • Alphapips** community with:

- **AI:** growth coaching (`/growthcheckin`), topic learning (`/learn_topic`), **personal agents** (`/agent`)
- **Tickets:** support channels with claim/close, Grok summaries, FAQ suggestions
- **Reminders:** one-off and recurring, including auto-detection from announcement embeds
- **Infra:** Railway PostgreSQL (`DATABASE_URL`) for bot hot path, Alembic migrations, FastAPI metrics, pytest. Supabase is for agents/telemetry and platform identity — not the Discord bot store.

See [docs/commands.md](docs/commands.md) for the full command list.

---

## Quick start

```bash
git clone https://github.com/Innersync-tech/alphapy.git && cd alphapy
pip install -r requirements.txt
cp .env.example .env   # edit: BOT_TOKEN, DATABASE_URL, optional GROK_API_KEY
alembic upgrade head   # or: alembic stamp head (existing DB)
python bot.py
```

**Tests:** `PYTHONPATH=. pytest tests/ -v` (matches CI; `pytest.ini` also sets `pythonpath = .`). CI also runs `--cov-fail-under=24` and a `diff-cover` gate against `origin/main`.

**Config:** [docs/configuration.md](docs/configuration.md) — env vars, multi-guild setup, feature config.

---

## Project structure

```
alphapy/
├── bot.py              # Entrypoint
├── api.py              # FastAPI (health, metrics, reminders API)
├── config.py
├── cogs/               # Slash commands & features (growth, learn, ticketbot, reminders, agents, …)
├── agents/             # Multi-user agent runtime (reflection, skills, policy, memory)
├── utils/              # DB, metrics, timezone, …
├── gpt/                # Grok/LLM helpers, dataset_loader (learn_topic)
├── tests/
├── alembic/            # Migrations
├── data/prompts/       # Local knowledge (.md)
└── docs/               # Configuration, API, migrations, security, playbook
```

---

## Configuration

| Required | Optional |
|----------|----------|
| `BOT_TOKEN` | `GROK_API_KEY` / `OPENAI_API_KEY` |
| `DATABASE_URL` | |
| | `ALPHAPY_AGENTS_ENABLED`, `ALPHAPY_AGENTS_MEMORY_BACKEND` (agents) |
| | `API_KEY` (API auth), Supabase vars, ticket/reminder config |

Full list and multi-guild setup: [docs/configuration.md](docs/configuration.md).  

---

## Features (summary)

### AI & personal agents

- **Growth check-in:** `/growthcheckin` — Grok coaching with optional reflection context
- **Alphapy Agents:** `/agent start` — personal reflection agent for linked users (`/link` required); guild enable via `/config agents toggle`. See [docs/alphapy-agents-architecture.md](docs/alphapy-agents-architecture.md) and [docs/agents-safety-guidelines.md](docs/agents-safety-guidelines.md).

### System & Information

- **Status commands:** `/innersync` (platform info), `/version`, `/health`, `/gptstatus`, `/release` (owner only; Alphapy or App)
- **Command listing:** `/commands` with categorized display and admin options

### Reminders

- **One-off:** from embeds (event time) or `/add_reminder`; trigger at T−60 and T0; deleted after send.
- **Recurring:** by weekday + time; not deleted. Idempotency via `last_sent_at`.
- Logs to that guild’s `system.log_channel_id`. Details: [AGENTS.md](AGENTS.md) (EmbedReminderWatcher, ReminderManager).

### Ticket system

- Channels under a ticket category; buttons: **Claim**, **Close** (Grok summary), **Archive ticket** (after close; deletes the channel), **Suggest reply** (staff, ephemeral Grok draft).
- FAQ suggestions from similar closed tickets; staff role and escalation config.
- [AGENTS.md](AGENTS.md) and [docs/configuration.md](docs/configuration.md).

### API

- Health: `GET /api/health`, `GET /api/health/history`
- Metrics: `GET /api/dashboard/metrics`, `GET /top-commands` (metrics may include optional `agent_sessions` for Mind `/agent` observability)
- Reminders CRUD: `GET/POST/PUT/DELETE /api/reminders` (Supabase JWT; path/body user id must match JWT `sub`)

Full reference: [docs/api.md](docs/api.md).

### Migrations & analytics

- **Migrations:** Alembic CLI only (`alembic upgrade head`). There are no Discord `/migrate` commands. [docs/migrations.md](docs/migrations.md).
- **Analytics:** Commands in `audit_logs`; telemetry to Supabase for dashboard.

---

## Architecture

```
┌─────────────────┐         ┌──────────────────┐
│   alphapy       │         │ alphapy-dashboard│
│   (Discord Bot) │ ◄─────► │  (Next.js Web)   │
│ Commands, AI,   │         │ Config, metrics, │
│ Tickets, etc.   │         │ charts, API proxy│
└────────┬────────┘         └────────┬─────────┘
         │ Railway Postgres          │
         │ (DATABASE_URL)            │
         └────────── Supabase ───────┘
           (agents / telemetry / identity)
```

---

## After adding the bot to a new server

1. **Configure channels and features:** [docs/configuration.md](docs/configuration.md) (multi-guild setup).
2. **Checklist and tests:** [docs/OPERATIONAL_PLAYBOOK.md](docs/OPERATIONAL_PLAYBOOK.md).

---

## Contributing

- Fork, create a branch (`feature/…` or `fix/…`), commit, push, open a PR.
- Keep the modular structure and test coverage in mind.

---

## Related

| Repo | Role |
|------|------|
| [Alphapy-Dashboard](https://github.com/Innersync-tech/Alphapy-Dashboard) | Guild control panel |
| [alphapy-website](https://github.com/Innersync-tech/alphapy-website) | Pricing / checkout |
| [Innersync_Core](https://github.com/Innersync-tech/Innersync_Core) | Identity, billing, webhooks |
| [mintlify-docs](https://github.com/Innersync-tech/mintlify-docs) | Public docs |

---

## License & contact

- **License:** [Apache-2.0](LICENSE)
- **Legal:** [Terms of Service](docs/terms-of-service.md), [Privacy Policy](docs/privacy-policy.md)
- **Contact:** `support@innersync.tech` or open an issue.
