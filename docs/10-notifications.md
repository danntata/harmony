# 10. Notification System Design

## 10.1 Architecture

**MVP:** slim custom dispatcher (worker job + Redis) — one table-driven router, no extra service. **Scale-up path:** swap the router for Novu (self-hostable) behind the same internal interface; templates and preferences already model Novu's shapes so migration is config, not rewrite.

```
event (worker/API) ─▶ dispatch(notif) ─▶ preference resolution (type × channel, per user)
                                       ─▶ quiet hours check (user TZ; urgent types exempt)
                                       ─▶ frequency cap (Redis counter, max_per_day)
                                       ─▶ fan-out: push │ email │ in_app │ telegram/discord
                                       └▶ delivery log (status, opened/clicked)
```

## 10.2 Channels

| Channel | Stack | Notes |
|---|---|---|
| Web Push | VAPID + Serwist service worker | works desktop + mobile PWA incl. iOS 16.4+; payload = title/body/deep-link; subscription rows in `push_subscriptions`, pruned on 410 Gone |
| Email | Resend (cloud) / SMTP (self-host) via one `EmailSender` interface | React Email templates in `packages/emails`, themed from `tenant_branding.email_theme`; List-Unsubscribe header + one-tap link on every mail |
| In-app | `notifications` table + bell | unread badge via lightweight poll (30 s) on MVP; SSE later |
| Telegram/Discord | outbound webhooks | power users, per-user webhook URL in settings |

## 10.3 Types × defaults

| Type | Default channels | Urgency (quiet-hours exempt?) | Example copy |
|---|---|---|---|
| `analysis_complete` | push + in_app + email | no | "Your NVDA deep-dive is ready — Portfolio Manager rating: BUY (4/5)" |
| `signal` | push + in_app | no | "New BUY signal on AMD (watchlist) — confidence 72%" |
| `price_alert` | push + in_app | **yes** | "NVDA entered your entry zone (172–176)" |
| `risk_alert` | push + email + in_app | **yes** | "Stop-loss proximity: TSLA within 2% of 214.00" / "NVDA now 34% of portfolio — concentration threshold breached" |
| `market_event` | in_app | no | "MSFT (watchlist) reports earnings tomorrow" / "Unusual sentiment shift detected on NVDA" |
| `digest` | email | no (sent at user-local 7:00) | "Your daily AI market brief" (tier-gated) |

## 10.4 Preference model & UX rules

- Matrix UI: type × channel toggles (`notification_preferences`), plus global quiet hours (user timezone from `users.timezone`), `max_per_day` cap, digest cadence (daily/weekly/off).
- Deferred non-urgent notifications during quiet hours are **batched** into one "while you were away" push at quiet-hours end, not dropped.
- Every email footer: unsubscribe-this-type (one tap, signed token, no login) + manage-all link + tenant-branded identity + the research-not-advice disclaimer.
- Copy rule enforced at the template layer: language is always "research/analysis/signal", never "advice/recommendation to buy". Templates hold the disclaimer block as a non-removable partial.

## 10.5 Templates (admin-editable)

`notification_templates(tenant_id, notif_type, channel, subject_tmpl, body_tmpl, updated_by)` — Jinja-style variables (`{{ticker}}`, `{{rating}}`, `{{brand_name}}`, `{{deep_link}}`), validated against each type's variable whitelist on save, with a "send test to me" button. Missing tenant template → platform default.

## 10.6 Delivery pipeline details

- Dispatch is an arq job per notification batch → retries with backoff per channel; a dead-letter list in Redis surfaces in admin health.
- `notification_clicked` (PostHog) fired from the SW `notificationclick` handler and email link redirects — feeds CTR-by-type dashboard.
- Digest builder (scheduler, hourly tick): selects users whose local time = send hour, composes from their watchlist decisions/signals in the last period, skips if nothing meaningful (no empty digests).
