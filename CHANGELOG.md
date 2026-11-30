# Changelog

## 0.6.1 - 2026-11-30

### Fixed

- Check the active Codex account after 15 seconds, or the configured usage TTL
  if shorter, instead of waiting for the normal 120-second cache interval.
  Reuse the shared reader and preserve provider cooldowns and scheduled retries.
- Read active-account usage before reserve accounts. Reuse eligible cached
  reserves immediately and refresh reserves only when selection needs them,
  keeping healthy active accounts independent of slow reserve requests.
- Keep pending manual Force visible across later monitor checks while retaining
  the existing discard consent, account guards, rollback, and daemon shutdown rules.

### Maintenance

- Record quota-detection, switch-start, reload-start, and finish timestamps for
  stages reached. Preserve the last attempt and its outcome after healthy checks,
  and report the monitor's launch version and active-account reading interval.
- Add fictitious-clock and simulated-daemon regressions for early detection,
  cache reuse, shorter configured intervals, throttling, slow candidates,
  timing diagnostics, failed reloads, and retained Force state.
- Document the reproduced cache delay and native notification limits. The
  shorter interval does not guarantee completion before quota exhaustion;
  network delays and graceful daemon shutdown can still postpone a change.

## 0.6.0 - 2026-11-28

### Added

- Add opt-in automatic Codex account changes with a `p` settings dialog. Configure
  one remaining-quota threshold from 3 to 95 percent and whether temporary chats
  may be closed automatically. Automation and automatic Force are disabled by default.
- Choose another saved Codex account above that same threshold in every quota
  window, prioritizing the nearest reset, then greater remaining capacity and a
  stable registration ID. Exclude failed, stale, blocked, and undated readings.
- Keep checking after the picker closes through a Herdr-owned monitor action
  and a one-shot startup hook. Preserve preferences outside source checkouts,
  retain custom Codex and SQLite homes, and replace the monitor after checkout
  or storage-scope changes. Stop it when disabled or its owning server exits.
- Apply accounts through the existing guarded switch and chat-reload transaction.
  Recheck the current login, configuration revision, and availability before
  applying changes. Require manual Force unless automatic discard was enabled.
- Show automation state and actionable reasons in the picker, select pending
  Force destinations on opening, and notify only on meaningful changes. Keep
  the current account when no alternative is eligible and continue checking.

### Fixed

- Respect the shared usage-cache interval after permanent read failures, while
  preserving scheduled retries, API cooldowns, manual refresh, and new-login
  recovery. Do not repeat failed requests on every monitor cycle.

### Maintenance

- Add fictitious-account regressions for selection, settings, cancellation,
  automatic Force, rollback, shared-cache reads, and notification deduplication.
  Cover mouse confirmation and monitor lifecycle with isolated Herdr servers.
- Verify that managed upgrades, uninstall, reinstall, and local linking preserve
  automatic-change preferences alongside existing account records.
- Update the guide and technical design. Claude account automation remains
  deferred; this release automates Codex only and does not resume tasks already
  interrupted by exhausted quota.

## 0.5.3 - 2026-11-28

### Fixed

- Keep the temporary-chat Force confirmation available in small panes instead
  of silently cancelling the account switch before showing the dialog.
- Use the available outer rows when needed. If the warning and chat list still
  cannot fit, ask to enlarge the pane and wait for resizing or Escape without
  accepting Enter or Force before the list is visible.

### Maintenance

- Add isolated picker and native terminal regressions for small layouts,
  cancellation, ignored hidden confirmations, and recovery after resizing.
- Document the layout defect and preserve the agreed automatic account-change
  design and test plan as future work; automatic account rotation is not enabled
  by this release.

## 0.5.2 - 2026-11-10

### Fixed

- Find Codex in common current-user and system install directories when the
  picker's inherited PATH cannot find it. Respect explicit configuration and
  existing PATH choices, using portable HOME and XDG paths for fallback lookup.
- Extend only Codex subprocess search paths with launcher and fallback
  directories so npm and version-manager launchers can find their runtime,
  preserving inherited runtime preference and Herdr's global environment.
- Honor `codex_bin` in the plugin configuration, including home-relative paths,
  while keeping `ACCOUNT_HUB_CODEX_BIN` as the higher-priority override.
- Show safe OS error codes for sign-in launch failures instead of assuming the
  CLI is uninstalled. Preserve existing logins when startup fails.

### Maintenance

- Add isolated subprocess regressions for automatic user npm discovery,
  launcher/runtime lookup, configured paths containing spaces, PATH priority,
  XDG locations, configuration precedence, and safe launch-error reporting.
- Document portable discovery, custom installations, and the confirmed
  picker-versus-terminal environment diagnosis.

## 0.5.1 - 2026-11-09

### Fixed

- Apply a completed picker re-login automatically when it belongs to the
  current Codex account, reloading saved chats through the existing daemon
  restart and verification flow. Reauthenticating another account only updates
  its saved registration.
- Cancel automatic application if the active login changes during sign-in,
  provider verification, or a temporary-chat confirmation. Retain the new saved
  login for explicit application and keep temporary-chat discard behind Force.
- Preserve freshly saved re-login credentials instead of replacing them with
  the old live tokens when their account and session metadata match.

### Maintenance

- Share picker application, progress, failure handling, and Force confirmation
  between explicit account switching and current-account reauthentication.
- Cover active and inactive re-login, concurrent account changes, cancellation,
  normal token rotation, workspace mismatches, absent daemons, and failed reloads
  with fictitious credentials. Extend the native Codex test to verify a guarded
  current-account reload while preserving saved-chat IDs, titles, and directories.
- Document automatic picker reload and the explicit save/apply behavior of the
  standalone sign-in command.

## 0.5.0 - 2026-10-23

### Added

- Identify every temporary Codex chat blocking an account switch in a numbered,
  scrollable dialog with its directory, title, and short chat reference.
- Offer Force by keyboard (`f`) or mouse to discard the listed temporary chats
  during the normal daemon restart and continue switching accounts. Keep the
  unsaved-content warning visible; Escape cancels and Enter does not force.

### Fixed

- Recheck temporary chats after credential verification and immediately before
  restarting. Require new confirmation when another temporary chat appears,
  and preserve a confirmed chat if it has become persistent.
- Retain saved-chat ID, title, directory, and account verification during forced
  switches. Report possible temporary-chat loss even when account rollback fails.

### Maintenance

- Add isolated regressions for numbered diagnostics, scrolling, keyboard/mouse
  confirmation, concurrent chat changes, and failed-switch recovery.
- Extend the optional native Codex test to verify temporary-chat discard while
  two saved chats reconnect with unchanged IDs, titles, and working directories.
- Document the Force workflow, investigation evidence, and daemon API limits.

## 0.4.1 - 2026-10-15

### Fixed

- Bring reset expiry dates closer to their counts and increase spacing before
  account details, preserving fixed columns and centered unavailable markers.

## 0.4.0 - 2026-10-14

### Added

- Show the nearest available Codex reset expiry beside the reset count in
  `YYYY/MM/DD HH:MM UTC` format, using the existing per-account usage refresh
  and cache. Refresh the date after reset consumption and switch verification.
- Fetch expiry details only for positive reset counts when complete details are
  absent from the usage response. Respect detail-request cooldowns during manual
  refresh and preserve usage/count readings when expiry details cannot be read.

### Changed

- Keep reset count, expiry, and account email columns aligned with matching
  four-space gaps. Center unavailable `-` placeholders within their columns.
- Show `-` for expiry when resets are unavailable or zero, or when expiry
  details are missing, malformed, incomplete, undated, or already expired.

### Maintenance

- Share reset availability and expiry filtering between the picker and the
  redemption confirmation, preserving the existing earliest-expiry selection.
- Add isolated regressions for account-specific expiry caching, UTC formatting,
  provider failures/cooldowns, post-reset refresh, and picker column alignment.
- Update the usage guide and reset troubleshooting notes.

## 0.3.3 - 2026-10-11

### Fixed

- Show recognized OpenAI error codes in Codex switch refusals and cached login
  problems instead of grouped descriptions, preserving the existing sign-in
  guidance and protection of the active account.
- Fall back to the HTTP status when no recognized provider code is available,
  without displaying raw error messages or response bodies.

### Maintenance

- Cover provider error codes, HTTP fallback, and cached refusal display with
  isolated regression tests, and update the authentication troubleshooting notes.
- Include the previously committed LICENSE copyright attribution to Yuri Gomes.

## 0.3.2 - 2026-10-10

### Maintenance

- Use the official Account Hub manifest and identity for local editing, removing
  the separate generated manifest and linking helper. The official plugin ID,
  display name, durable account storage, and managed update flow remain stable.
- Extend isolated Herdr integration checks to cover local linking, unlinking,
  and returning to a managed installation while preserving account records.
- Exclude additional local manifests from Git and reject them in release checks.
- Align contributor, storage, and publishing documentation with the single
  official manifest workflow and record the verified local storage transition.
- Include the repository's existing Dependabot configuration template.

## 0.3.1 - 2026-10-10

### Fixed

- Keep the picker open when another account operation holds the shared lock.
  Preserve the last usage reading, show a waiting notice, and retry refresh
  after the lock becomes available. Escape remains available while waiting.
- Add a blank line between the Codex and Claude Code sections, including when
  no Codex accounts have been saved.

### Maintenance

- Add a single-command release pipeline that validates the requested version
  against the official manifest and changelog, runs checks, commits with English
  Conventional Commits, pushes the exact commit/tag, and publishes the matching
  changelog notes as the GitHub Release body.
- Preserve the release commit when publication fails so repeating the same
  command resumes without another commit or replacing an existing tag.
- Consolidate the check entrypoint under `tests/` and cover release operations
  with temporary Git repositories and a fake GitHub CLI.

## 0.3.0 - 2026-10-10

### Added

- Click any account-row column to open its switch confirmation. The complete
  Codex reset column opens the reset confirmation instead.
- Click Enter/Esc in confirmation, text-input, and provider-selection modals.
  Provider options can also be selected by mouse. Keyboard navigation remains
  available, and clicks outside action labels do not confirm or cancel dialogs.
- Pink terminal hyperlink to GitHub Sponsors in the picker footer.
- Durable storage keyed to the stable plugin ID.
  Installation and first launch migrate legacy private files before source
  checkout cleanup, preserving registrations, credentials, settings, selection,
  caches, backups, and pending reset operations.

### Fixed

- Recognize the current login and prevent duplicate registrations by normalized
  email within each provider. UUIDs still address stored accounts, and credential
  synchronization requires an explicitly selected, matching authentication grant.
- Recover automatically from temporary usage-read failures with bounded retries,
  while respecting provider cooldowns and excluding authentication/renewal failures.
- Repaint the picker after resizes, confirmations, sign-in, and switching so
  stale terminal coordinates do not corrupt account rows or the footer link.
- Keep the current-account marker visible alongside an account error marker.

### Compatibility

- Default private storage moved from checkout-local `.local/` to the plugin's
  Herdr state/config directories. Legacy paths become compatibility links.
  Overrides must also stay outside source checkouts. Conflicting data or a legacy
  move across filesystems aborts preparation instead of replacing credentials.
- Mouse and keyboard account switching both require confirmation for Claude too.

### Maintenance

- Rename the source repository to `C0R0NELL/herdr-account-hub` while retaining the
  official manifest ID.
- Shorten the README, add a usage guide and publishing notes, and organize checks
  in `tests/`, including native-terminal and managed-upgrade regressions.
