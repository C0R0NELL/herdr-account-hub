---
module: account-hub
date: 2026-11-30
problem_type: runtime_error
component: auto-change
tags: [codex, usage-cache, detection-delay, diagnostics]
---

# Evidence

The user reported a separate WSL installation completing an automatic account
change about one minute after chats had already hit their quota. SSH access to
that WSL required authentication, so its runtime, version and exact timing were
not inspected. Do not present the local reproduction as proof of its timeline.

A fictitious clock and the existing usage reader reproduced a concrete delay:
the first reading reported 20% remaining, then the fake provider reached 100%
used after 30 seconds. With a 15% threshold, version 0.6.0 continued returning
`healthy` through 120 seconds and attempted a switch at 121 seconds. The shared
120-second cache caused that reproducible detection delay. Daemon shutdown and
reconnection introduce separate delays; restarting Herdr does not shorten the
usage-cache interval.

# Native notification limits

The official [app-server reference](https://learn.chatgpt.com/docs/app-server)
documents `account/rateLimits/updated`. Inspection of Codex rust-v0.167.0 showed:

- [`handle_token_count_event`](https://github.com/openai/codex/blob/rust-v0.167.0/codex-rs/app-server/src/bespoke_event_handling.rs)
  sends quota updates through a thread-scoped sender.
- [`ThreadScopedOutgoingMessageSender`](https://github.com/openai/codex/blob/rust-v0.167.0/codex-rs/app-server/src/outgoing_message.rs)
  forwards those messages to its subscribed connection IDs, not every observer.
- [`get_account_rate_limits_response`](https://github.com/openai/codex/blob/rust-v0.167.0/codex-rs/app-server/src/request_processors/account_processor.rs)
  fetches backend usage. Calling it repeatedly is not guaranteed to read a local
  in-memory snapshot without a provider request.

Do not subscribe the plugin to ordinary chats or introduce an approval-handling
client just to observe quota. The implementation uses the established usage
reader with a shorter active-account interval instead.

# Solution and limits

Refresh only the active registration after 15 seconds, or the user's usage TTL
if shorter. Use the same UUID-keyed cache and serialized reader. Existing
`Retry-After`, retry scheduling, authentication handling and manual refresh keep
their behavior. A failed read never authorizes switching based on old numbers.

Read the active account first. Reuse valid reserve readings immediately; fetch
reserves under their normal cache policy when no eligible cached target exists.
Do not make a healthy active account wait for unrelated reserve requests.

Record `usage_read_at`, `detected_at`, `switch_started_at`, `reload_started_at`
and `finished_at` for stages actually reached. Keep the last attempt and its
outcome in `last_attempts.codex` after the current state becomes healthy. These
are private operational timestamps, not credentials. Record the monitor's
launch version separately from the manifest currently on disk.

The 15-second interval is not an upper bound on total switch time. Network
timeouts, provider cooldowns, the shared operation lock and the official daemon
restart can extend it. Preserve shutdown settings, temporary-chat consent,
rollback, saved-chat verification and the explicit no-automatic-task-replay rule.

# Verification

`tests/test_auto_change.py` uses fictitious logins, HTTP responses, a controlled
clock and the simulated daemon to verify early detection, cache reuse, throttling,
slow reserve collection, timestamps, failure outcomes and retained Force state.
Run the full gate with `python3 -B tests/check_switcher.py`. No real account
switch, provider authentication or work daemon restart is needed for these tests.
