---
title: Security
description: Security practices for Alphapy configuration, webhooks, and operations.
---

# Security Reference

---

## Application-level security

### API authentication (`api.py`)

The FastAPI layer uses two authentication mechanisms, applied in order:

1. **Supabase JWT** — `Authorization: Bearer <token>` header. Token is validated by calling `SUPABASE_URL/auth/v1/user` using an async HTTP client (non-blocking).
2. **Static API key** — `X-Api-Key` header. Only checked if JWT validation fails and `API_KEY` is set. Service-only routes such as `POST /api/reflections/revoke` and `GET /api/hermit/growth-checkins` require this key and return `503` when it is unset.

If neither `API_KEY` nor `SUPABASE_URL` are configured, the API runs in **unauthenticated mode** and logs a startup warning. This mode is intentional for local development only — always set at least one auth mechanism in production.

For production hardening, enable:
- `APP_ENV=production`
- `STRICT_SECURITY_MODE=1`

With strict mode enabled, API startup fails fast if critical auth/webhook secrets are missing, instead of only logging warnings.

**Never trust `X-User-ID` or similar forwarded-identity headers.** User identity is always derived from verified JWT claims only.

### Webhook HMAC validation (`webhooks/common.py`)

All inbound webhooks (premium invalidation, reflections, founder, legal-update, Discord link) are verified with `HMAC-SHA256`. The shared utility `validate_webhook_signature()` uses `hmac.compare_digest` to prevent timing attacks.

**Fail-closed behavior (2026-06-21):** When `APP_ENV=production` or `STRICT_SECURITY_MODE=1` is set, any webhook whose `*_WEBHOOK_SECRET` env var is absent returns `HTTP 503 Service Unavailable` immediately — the endpoint does not execute. Previously, missing secrets caused validation to be silently skipped. In non-production environments, missing secrets still emit a debug log and skip validation (development convenience only).

All of the following secrets are **required in production**:

| Secret | Protects |
|---|---|
| `PREMIUM_INVALIDATE_WEBHOOK_SECRET` | Premium subscription invalidation |
| `APP_REFLECTIONS_WEBHOOK_SECRET` | Reflection sync from Core-API |
| `DISCORD_LINK_WEBHOOK_SECRET` | Discord ↔ Innersync identity link/unlink |
| `FOUNDER_WEBHOOK_SECRET` | Founder welcome DM trigger |
| `LEGAL_UPDATE_WEBHOOK_SECRET` | ToS / Privacy Policy change notifications |

Leaving any of these unset in production means the corresponding endpoint is either unaccessible (503) or publicly triggerable — configure all of them before deploying.

### Rate limiting (`api.py` — `RateLimitMiddleware`)

In-memory, IP-based sliding-window rate limiter applied to all endpoints:

| Endpoint type | Limit |
|---|---|
| Health/metrics probes | 60 req/min |
| HMAC `/webhooks/*` and `POST /api/reflections/revoke` | 60 req/min (must not share the generic write cap — a 429 drops remote-copy deletes) |
| Read requests (GET) | 30 req/min |
| Write requests (POST/PUT/DELETE) | 10 req/min |

The in-memory store is cleaned every 10 minutes. Note: this is a single-instance limiter — it does not share state across multiple API replicas.

### Agent session quotas (Discord `/agent`)

Separate from API IP rate limits. Enforced in `start_agent_session()` via `check_and_increment_agent_session_quota()` (`utils/premium_guard.py`).

| Tier | Daily `/agent start` cap |
|------|--------------------------|
| free | 10 |
| monthly | 25 |
| yearly / lifetime | unlimited |

- Storage: Railway table `agent_session_usage` (Alembic migration `024`)
- `/agent continue` and `/agent end` do not consume quota
- Fails open on DB error (same policy as GPT quota)
- Counters purged on GDPR erasure (`/delete_my_data`)

Tier constants: `AGENT_DAILY_SESSION_LIMIT` in `utils/premium_tiers.py`. See `docs/alphapy-agents-architecture.md` §6.

### Request tracing and API observability (`api.py`)

- `RequestObservabilityMiddleware` attaches/propagates `X-Request-ID` on every response.
- `GET /api/observability` exposes a **60-second** in-process rolling window (`OBS_WINDOW_SECONDS`) of API/webhook metrics:
  - `requests` / `sample_count` (in-window samples) and `window_seconds`
  - success rates
  - latency percentiles (`p50` needs ≥5 samples; `p95`/`p99` need ≥20)
  - Probe paths `/api/health`, `/api/observability`, `/api/metrics`, `/status`, `/health` are excluded (`_OBS_SKIP_PATHS`)
- `GET /api/observability` now requires `X-Api-Key` (service key) and returns `503` when no service key is configured.

This endpoint is intended for operational monitoring and troubleshooting.

### Input sanitization (`utils/sanitizer.py`)

- `safe_embed_text(text, limit)` — strips mentions, filters dangerous URL protocols, escapes Discord markdown, and truncates to `limit` characters. **Must be used for all user-supplied content placed in embeds.** As of 2026-06-21 this is enforced across the codebase with the following limits:

  | Context | Limit |
  |---|---|
  | Automod violation — message content | 200 chars |
  | Engagement challenge titles | 1 024 chars |
  | Discord display names (embed fields / author) | 256 chars |
  | Ticket descriptions | 3 800 chars |
  | General embed fields (default) | 1 024 chars |

- `safe_prompt()` — detects jailbreak patterns and neutralizes them before passing to LLM APIs.
- `safe_log_message()` — removes control characters and truncates before logging.

### Owner/admin IDs (`config.py`)

Bot owner and admin role IDs are loaded from environment variables `OWNER_IDS` and `ADMIN_ROLE_ID` (comma-separated integers). Hardcoding these values in source code is not allowed. When unset, both lists are **empty** — there are no hardcoded fallback owner/admin IDs.

### Dependency security

Known-vulnerable transitive dependencies are pinned explicitly in `requirements.txt`:

```
cryptography>=46.0.6
pyopenssl>=26.0.0
```

**CI scanning (2026-06-21):** `pip-audit` runs as a parallel CI job on every push to any branch. The job fails the build on any known CVE — vulnerabilities block merging without an explicit override. Run the same check locally before pushing:

```bash
pip-audit -r requirements.txt
```

### Privileged Discord commands

There is **no** `/migrate` (or `/migrate downgrade`) slash command. Schema changes use the Alembic CLI only (`alembic upgrade head` / `alembic downgrade`). Restrict production CLI access to operators.

- All admin commands use `validate_admin()` from `utils/validators.py`.
- Owner-only commands use `requires_owner()` decorator or an explicit `OWNER_IDS` check.

### Error disclosure

Internal exceptions must not be forwarded to Discord users or API clients. Log the full exception server-side with `logger.error(...)` and send only a generic message to the client (e.g. `"Database error. Please try again later."`).

---

## Google Drive (removed)

Google Drive is **not** part of the bot. `/learn_topic` reads only `data/prompts/*.md` and `*.txt`. Do not set `GOOGLE_CREDENTIALS_JSON`. Rotate and delete any leftover GCP service-account keys that were used for Drive.

## Security checklist

### Code-level (implemented)

- [x] Credentials not committed in source code
- [x] Webhook endpoints fail-closed (HTTP 503) when secrets are missing in production
- [x] `DISCORD_LINK_WEBHOOK_SECRET` enforced by startup strict mode check
- [x] `safe_embed_text()` applied to all user-supplied embed content with per-context limits
- [x] `pip-audit` runs in CI on every push; fails on any known CVE
- [x] User identity is JWT `sub` only — never trust `X-User-Id`

## Incident response

If a secret is compromised:

1. Rotate the Railway / Discord / webhook secret immediately and redeploy.
2. Review logs for unauthorized API or webhook traffic.
3. Document the incident.
