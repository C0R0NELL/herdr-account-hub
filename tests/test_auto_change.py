"""Automatic account selection; fictitious snapshots and credentials only."""
import copy
import importlib.util
import json
import math
import os
from pathlib import Path
import tempfile
import time
import unittest
import uuid
import urllib.error
from unittest.mock import patch


class AutoChange(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hub-auto-change-")
        self.env = patch.dict(os.environ, {
            "ACCOUNT_HUB_STATE_DIR": str(Path(self.temp.name, "state")),
            "ACCOUNT_HUB_CONFIG_DIR": str(Path(self.temp.name, "config")),
            "CODEX_HOME": str(Path(self.temp.name, "codex")),
            "CLAUDE_CONFIG_DIR": str(Path(self.temp.name, "claude")),
        })
        self.env.start()
        spec = importlib.util.spec_from_file_location(
            "auto_change_hub", Path(__file__).resolve().parents[1] / "switcher.py")
        self.S = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.S)
        self.now = 1800000000
        self.S._http_json = self.S._post_json = lambda *a, **k: self.fail("unexpected provider request")
        self.S.notify = lambda *a: None

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def row(self, name, remaining=50, reset=600, kind="codex", weekly=None):
        windows = [{"label": "5h", "percent": 100 - remaining,
                    "resets_at": self.now + reset, "blocked": False}]
        if weekly is not None:
            windows.append({"label": "weekly", "percent": 100 - weekly,
                            "resets_at": self.now + 86400, "blocked": False})
        return {"kind": kind, "id": name, "label": name, "state": "cached",
                "at": self.now - 10, "problem": None, "windows": windows}

    def choose(self, *rows, threshold=10):
        return self.S.auto_change_choice("codex", "current", list(rows), threshold, now=self.now)

    def test_same_threshold_controls_exit_and_strict_candidate_entry(self):
        rows = [self.row("current", 10), self.row("equal", 10, 5), self.row("enough", 10.1, 60)]
        decision = self.choose(*rows)
        self.assertEqual(decision["state"], "ready")
        self.assertEqual(decision["target"], "enough")

    def test_healthy_current_does_not_rebalance_to_an_earlier_reset(self):
        self.assertEqual(self.choose(self.row("current", 11), self.row("other", 90, 1))["state"], "healthy")

    def test_any_exhausted_window_excludes_a_candidate(self):
        decision = self.choose(self.row("current", 5), self.row("blocked-week", 80, 1, weekly=0),
                               self.row("good", 50, 60, weekly=11))
        self.assertEqual(decision["target"], "good")

    def test_weekly_threshold_also_triggers_switching(self):
        self.assertEqual(self.choose(self.row("current", 80, weekly=10), self.row("good"))["target"], "good")

    def test_nearest_reset_can_come_from_either_window(self):
        sooner = self.row("weekly-first", 20, 3600, weekly=70)
        sooner["windows"][1]["resets_at"] = self.now + 20
        decision = self.choose(self.row("current", 5), self.row("five-hour-first", 80, 60), sooner)
        self.assertEqual(decision["target"], "weekly-first")

    def test_provider_and_current_registration_never_leak_into_candidates(self):
        decision = self.choose(self.row("current", 0), self.row("claude-other", 99, 1, kind="claude"))
        self.assertEqual(decision["state"], "no_eligible_accounts")
        self.assertIsNone(decision["target"])

    def test_no_candidate_preserves_current_selection(self):
        self.assertEqual(self.choose(self.row("current", 0), self.row("low", 3))["state"], "no_eligible_accounts")

    def test_candidate_can_become_eligible_after_current_account_is_empty(self):
        current, other = self.row("current", 0), self.row("other", 0)
        self.assertIsNone(self.choose(current, other)["target"])
        other["windows"][0]["percent"] = 0
        self.assertEqual(self.choose(current, other)["target"], "other")

    def test_recent_cache_is_valid_but_stale_or_failed_snapshots_are_not(self):
        current = self.row("current", 0)
        for problem in ("needs re-login", "rate limited", "unreachable"):
            candidate = self.row("bad", 90, 1)
            candidate["problem"] = problem
            self.assertIsNone(self.choose(current, candidate)["target"])
        stale = self.row("old", 90)
        stale["at"] = self.now - self.S.USAGE_TTL_S - 1
        self.assertIsNone(self.choose(current, stale)["target"])
        self.assertEqual(self.choose(current, self.row("recent", 90))["target"], "recent")

    def test_unknown_current_usage_cannot_trigger_a_switch(self):
        for mutate in (lambda r: r.update(problem="unreachable"),
                       lambda r: r.update(at=None), lambda r: r.update(windows=[])):
            current = self.row("current", 0)
            mutate(current)
            self.assertEqual(self.choose(current, self.row("good"))["state"], "waiting_for_usage")

    def test_invalid_percentages_are_not_available_capacity(self):
        for value in (None, "50", True, -1, math.nan, math.inf):
            candidate = self.row("bad")
            candidate["windows"][0]["percent"] = value
            self.assertIsNone(self.choose(self.row("current", 0), candidate)["target"])

    def test_explicit_provider_block_overrides_remaining_percentage(self):
        candidate = self.row("bad", 90)
        candidate["windows"][0]["blocked"] = True
        self.assertIsNone(self.choose(self.row("current", 0), candidate)["target"])

    def test_missing_or_passed_candidate_reset_is_not_guessed(self):
        for value in (None, self.now, self.now - 1, math.nan, "tomorrow"):
            candidate = self.row("unknown-date", 90)
            candidate["windows"][0]["resets_at"] = value
            self.assertIsNone(self.choose(self.row("current", 0), candidate)["target"])

    def test_tied_reset_prefers_capacity_then_stable_id(self):
        decision = self.choose(self.row("current", 0), self.row("c", 50), self.row("b", 80), self.row("a", 80))
        self.assertEqual(decision["target"], "a")

    def test_threshold_bounds_and_invalid_values(self):
        for threshold in (3, 95, 10.5):
            self.assertEqual(self.choose(self.row("current", 0), self.row("good", 99), threshold=threshold)["target"], "good")
        for threshold in (2, 96, True, "10", None, math.nan):
            with self.assertRaises(self.S.SwitchError):
                self.choose(self.row("current", 0), threshold=threshold)

    def test_selection_does_not_mutate_usage_snapshots(self):
        rows = [self.row("current", 0), self.row("good", 80)]
        before = copy.deepcopy(rows)
        self.choose(*rows)
        self.assertEqual(rows, before)

    def test_defaults_are_off_and_do_not_create_a_settings_file(self):
        settings = self.S.auto_change_settings()
        self.assertFalse(settings["enabled"])
        self.assertFalse(settings["ignore_temp_chats"])
        self.assertEqual(settings["threshold"], 10)
        self.assertFalse(Path(self.S.AUTO_CONFIG).exists())

    def test_settings_persist_outside_checkout_and_reload_without_reimporting(self):
        self.S.save_auto_change_settings(True, 12.5, False)
        first = self.S.auto_change_settings()
        self.assertTrue(first["enabled"])
        self.assertEqual(first["threshold"], 12.5)
        self.assertEqual(Path(self.S.AUTO_CONFIG).parent, Path(self.S.CONFIG_DIR))
        self.assertEqual(Path(self.S.AUTO_CONFIG).stat().st_mode & 0o777, 0o600)
        self.S.save_auto_change_settings(False, 20, True)
        second = self.S.auto_change_settings()
        self.assertFalse(second["enabled"])
        self.assertNotEqual(second["revision"], first["revision"])

    def test_settings_preserve_unknown_fields_and_other_plugin_configuration(self):
        self.S.save_auto_change_settings(False, 10, False)
        path = Path(self.S.AUTO_CONFIG)
        contents = json.loads(path.read_text())
        contents["future_option"] = {"keep": True}
        path.write_text(json.dumps(contents))
        other = path.parent / 'config.toml'
        other.write_text('notify = false\nusage_ttl_s = 987\n')
        self.S.save_auto_change_settings(True, 10, False)
        self.assertEqual(json.loads(path.read_text())["future_option"], {"keep": True})
        self.assertEqual(other.read_text(), 'notify = false\nusage_ttl_s = 987\n')

    def test_invalid_or_newer_configuration_cannot_enable_automation(self):
        self.S.save_auto_change_settings(False, 10, False)
        for contents in ('{', '[]', '{"version": 2, "enabled": true}',
                         '{"version": 1, "enabled": "yes", "threshold": 10}'):
            Path(self.S.AUTO_CONFIG).write_text(contents)
            settings = self.S.auto_change_settings()
            self.assertFalse(settings["enabled"])
            self.assertTrue(settings["problem"])

    def test_invalid_settings_do_not_overwrite_a_valid_configuration(self):
        self.S.save_auto_change_settings(False, 10, False)
        before = Path(self.S.AUTO_CONFIG).read_bytes()
        for args in ((True, 2, False), (True, 96, False), ('yes', 10, False), (True, 10, 'yes')):
            with self.assertRaises(self.S.SwitchError):
                self.S.save_auto_change_settings(*args)
            self.assertEqual(Path(self.S.AUTO_CONFIG).read_bytes(), before)

    def test_settings_capture_custom_codex_and_database_scope(self):
        database = str(Path(self.temp.name, 'custom database'))
        with patch.dict(os.environ, CODEX_SQLITE_HOME=database):
            self.S.save_auto_change_settings(True, 10, False)
        scope = self.S.auto_change_settings()['scope']
        self.assertEqual(scope['codex_home'], str(Path(self.temp.name, 'codex')))
        self.assertEqual(scope['codex_sqlite_home'], database)

    def test_recent_usage_is_shared_between_monitor_steps_and_picker_reads(self):
        from tests.test_usage_picker import UsagePicker
        fixture = UsagePicker()
        fixture.setUp()
        try:
            S = fixture.S
            S.BACKENDS['codex'].read_live = lambda: fixture.profiles[0]['payload']
            S.save_auto_change_settings(True, 10, False)
            self.assertEqual(S.auto_change_step('codex')['state'], 'healthy')
            reads = len(fixture.reads)
            self.assertGreater(reads, 0)
            S.auto_change_step('codex')
            S.usage_rows(['codex'], refresh=False)
            self.assertEqual(len(fixture.reads), reads)
        finally:
            fixture.tearDown()

    def test_permanent_usage_failure_is_not_retried_on_every_monitor_tick(self):
        from tests.test_usage_picker import UsagePicker
        fixture = UsagePicker()
        fixture.setUp()
        try:
            S = fixture.S
            S.BACKENDS['codex'].read_live = lambda: fixture.profiles[0]['payload']
            native = S._http_json
            failed_reads = []
            def read(url, headers):
                if headers['Authorization'] == 'Bearer Bravo':
                    failed_reads.append(url)
                    raise urllib.error.HTTPError(url, 403, 'refused', {}, None)
                return native(url, headers)
            S._http_json = read
            S.save_auto_change_settings(True, 10, False)
            S.usage_rows(['codex'])
            self.assertEqual(S.auto_change_step('codex')['state'], 'healthy')
            attempts = len(failed_reads)
            self.assertGreater(attempts, 0)
            for _ in range(3):
                self.assertEqual(S.auto_change_step('codex')['state'], 'healthy')
            self.assertEqual(len(failed_reads), attempts)
            renewed = S.get_profile('codex', fixture.profiles[1]['id'])
            renewed['payload']['auth']['tokens']['access_token'] = 'Bravo-new'
            S.write_profile(renewed)
            fixture.percent['Bravo-new'] = 30
            S.usage_rows(['codex'])
            self.assertTrue(any(token == 'Bravo-new' for token, account in fixture.reads))
        finally:
            fixture.tearDown()


class AutoChangeCadence(unittest.TestCase):
    def setUp(self):
        from tests.test_usage_picker import UsagePicker
        self.fixture = UsagePicker()
        self.fixture.setUp()
        self.S = self.fixture.S
        self.clock = [1800000000.0]
        self.time = patch.object(self.S.time, 'time', side_effect=lambda: self.clock[0])
        self.time.start()
        self.S.BACKENDS['codex'].read_live = lambda: self.fixture.profiles[0]['payload']
        self.fixture.percent['Alpha'] = 80
        self.S.save_auto_change_settings(True, 15, False)
        self.switch = patch.object(self.S, 'switch', return_value='simulated switch')
        self.applied = self.switch.start()

    def tearDown(self):
        self.switch.stop()
        self.time.stop()
        self.fixture.tearDown()

    def test_current_account_detects_threshold_before_the_normal_cache_expires(self):
        self.assertEqual(self.S.auto_change_step('codex')['state'], 'healthy')
        self.S.usage_rows(['codex'])  # Warm the existing, shared reserve cache.
        before = len(self.fixture.reads)
        self.clock[0] += 16
        self.fixture.percent['Alpha'] = 85
        self.assertEqual(self.S.auto_change_step('codex')['state'], 'switched')
        self.assertEqual([name for name, _ in self.fixture.reads[before:]], ['Alpha'])
        self.applied.assert_called_once()

    def test_healthy_current_does_not_wait_for_unneeded_reserve_requests(self):
        native = self.S._http_json
        def read(url, headers):
            if headers['Authorization'] != 'Bearer Alpha':
                self.fail('A healthy active account waited for a reserve request')
            return native(url, headers)
        self.S._http_json = read
        self.assertEqual(self.S.auto_change_step('codex')['state'], 'healthy')
        self.assertEqual(len(self.fixture.reads), 1)
        self.applied.assert_not_called()

    def test_monitor_ticks_reuse_recent_current_reading(self):
        self.S.auto_change_step('codex')
        before = len(self.fixture.reads)
        for seconds in (5, 5, 4):
            self.clock[0] += seconds
            self.S.auto_change_step('codex')
        self.assertEqual(len(self.fixture.reads), before)
        self.applied.assert_not_called()

    def test_shorter_user_cache_interval_is_preserved(self):
        self.S.USAGE_TTL_S = 5
        self.S.auto_change_step('codex')
        self.clock[0] += 6
        self.fixture.percent['Alpha'] = 86
        self.assertEqual(self.S.auto_change_step('codex')['state'], 'switched')
        self.applied.assert_called_once()

    def test_current_read_respects_retry_after_without_switching_on_stale_usage(self):
        self.S.auto_change_step('codex')
        native = self.S._http_json
        failures = []
        def read(url, headers):
            if headers['Authorization'] == 'Bearer Alpha':
                failures.append(url)
                raise urllib.error.HTTPError(url, 429, 'limited', {'Retry-After': '60'}, None)
            return native(url, headers)
        self.S._http_json = read
        self.clock[0] += 16
        self.assertEqual(self.S.auto_change_step('codex')['state'], 'waiting_for_usage')
        self.clock[0] += 15
        self.S.auto_change_step('codex')
        self.assertEqual(len(failures), 1)
        self.assertEqual([name for name, _ in self.fixture.reads], ['Alpha'])
        self.applied.assert_not_called()

    def test_candidates_are_refreshed_when_needed_without_treating_stale_capacity_as_available(self):
        self.S.auto_change_step('codex')
        self.clock[0] += 16
        self.fixture.percent['Alpha'] = 100
        self.assertEqual(self.S.auto_change_step('codex')['state'], 'switched')
        self.assertGreater(len(self.fixture.reads), 2)
        self.applied.assert_called_once()

    def test_detection_is_recorded_before_slow_candidate_collection(self):
        self.S.auto_change_step('codex')
        self.clock[0] += 16
        detected_at = self.clock[0]
        self.fixture.percent['Alpha'] = 90
        native = self.S._http_json
        delayed = []
        def read(url, headers):
            if headers['Authorization'] != 'Bearer Alpha' and not delayed:
                progress = self.S._auto_state()['providers']['codex']
                self.assertEqual(progress['state'], 'checking_accounts')
                self.assertEqual(progress['detected_at'], detected_at)
                self.clock[0] += 30
                delayed.append(True)
            return native(url, headers)
        self.S._http_json = read
        result = self.S.auto_change_step('codex')
        self.assertEqual(result['state'], 'switched')
        self.assertEqual(result['detected_at'], detected_at)
        self.assertGreaterEqual(result['switch_started_at'] - result['detected_at'], 30)


class AutoExecution(unittest.TestCase):
    def setUp(self):
        from tests.test_codex_machine import MachineSwitch
        self.fixture = MachineSwitch()
        self.fixture.setUp()
        self.S = self.fixture.S
        self.now = time.time()
        self.rows = [{"kind": "codex", "id": profile["id"], "at": self.now,
                      "problem": None, "windows": [{"percent": 95 if index == 0 else 20,
                      "resets_at": self.now + 600 + 100 * index, "blocked": False}]}
                     for index, profile in enumerate(self.fixture.profiles)]
        self.S.usage_rows = lambda *a, **kw: copy.deepcopy(self.rows)
        self.notices = []
        self.S.notify = lambda *args: self.notices.append(args)
        self.S.save_auto_change_settings(True, 10, False)

    def tearDown(self):
        self.fixture.tearDown()

    def test_disabled_automation_performs_no_switch(self):
        self.S.save_auto_change_settings(False, 10, False)
        self.assertEqual(self.S.auto_change_step("codex")["state"], "off")
        self.assertEqual(self.fixture.restarts, 0)

    def test_auto_application_uses_existing_transaction_and_preserves_saved_chats(self):
        before = copy.deepcopy(self.fixture.threads)
        result = self.S.auto_change_step("codex")
        self.assertEqual(result["state"], "switched")
        self.assertEqual(self.S.active_profile("codex")["id"], self.fixture.profiles[1]["id"])
        self.assertEqual(self.fixture.restarts, 1)
        self.assertEqual(self.fixture.threads, before)
        self.assertEqual(len(self.notices), 1)

    def test_switch_records_detection_restart_and_completion_and_keeps_them_after_healthy_tick(self):
        native = self.S._run
        def run(argv, **kwargs):
            if argv[-1] == 'restart':
                progress = self.S._auto_state()['providers']['codex']
                self.assertEqual(progress['state'], 'switching')
                self.assertIn('reload_started_at', progress)
            return native(argv, **kwargs)
        self.S._run = run
        result = self.S.auto_change_step('codex')
        self.assertEqual(result['state'], 'switched')
        sequence = [result[field] for field in (
            'detected_at', 'switch_started_at', 'reload_started_at', 'finished_at')]
        self.assertEqual(sequence, sorted(sequence))
        self.assertGreaterEqual(result['total_seconds'], 0)
        self.assertEqual(self.S.auto_change_step('codex')['state'], 'healthy')
        last = self.S._auto_state()['last_attempts']['codex']
        self.assertEqual(last['state'], 'switched')
        self.assertEqual(last['reload_started_at'], result['reload_started_at'])

    def test_failed_reload_keeps_timing_without_claiming_completion(self):
        self.fixture.fail_restart = True
        result = self.S.auto_change_step('codex')
        self.assertEqual(result['state'], 'error')
        self.assertIn('detected_at', result)
        self.assertIn('switch_started_at', result)
        self.assertIn('reload_started_at', result)
        self.assertIn('finished_at', result)
        self.assertNotIn('completed_at', result)
        self.assertEqual(self.S._auto_state()['last_attempts']['codex']['state'], 'error')

    def test_absent_capacity_notifies_once_and_does_not_restart(self):
        for row in self.rows:
            row["windows"][0]["percent"] = 100
        for _ in range(3):
            self.assertEqual(self.S.auto_change_step("codex")["state"], "no_eligible_accounts")
        self.assertEqual(len(self.notices), 1)
        self.assertEqual(self.fixture.restarts, 0)

    def test_manual_force_required_never_discards_in_background(self):
        temp_id = str(uuid.uuid4())
        self.fixture.threads[temp_id] = {"name": "Draft", "cwd": self.fixture.temp.name, "ephemeral": True}
        for _ in range(2):
            result = self.S.auto_change_step("codex")
            self.assertEqual(result["state"], "waiting_for_force")
            self.assertEqual(self.S._auto_state()['providers']['codex']['state'], 'waiting_for_force')
        self.assertEqual(result["target"], self.fixture.profiles[1]["id"])
        self.assertIn(temp_id, self.fixture.threads)
        self.assertEqual(self.fixture.restarts, 0)
        self.assertEqual(len(self.notices), 1)

    def test_explicit_force_setting_discards_only_temporary_chats(self):
        self.S.save_auto_change_settings(True, 10, True)
        saved = copy.deepcopy(self.fixture.threads)
        self.fixture.threads[str(uuid.uuid4())] = {"name": "Draft", "cwd": self.fixture.temp.name, "ephemeral": True}
        result = self.S.auto_change_step("codex")
        self.assertEqual(result["state"], "switched")
        self.assertEqual(self.fixture.threads, saved)
        self.assertIn("temporary", " ".join(self.notices[0]))

    def test_disabling_during_target_verification_prevents_credential_writes(self):
        before = self.S.BACKENDS["codex"].read_live()
        def verify(kind, profile):
            self.S.save_auto_change_settings(False, 10, False)
            return profile["payload"]
        self.S.proven_payload = verify
        self.assertNotEqual(self.S.auto_change_step("codex")["state"], "switched")
        self.assertEqual(self.S.BACKENDS["codex"].read_live(), before)
        self.assertEqual(self.fixture.restarts, 0)

    def test_external_account_change_invalidates_pending_automatic_selection(self):
        replacement = self.fixture.profiles[2]["payload"]
        def verify(kind, profile):
            self.S.BACKENDS["codex"].write_live(replacement)
            return profile["payload"]
        self.S.proven_payload = verify
        self.assertNotEqual(self.S.auto_change_step("codex")["state"], "switched")
        self.assertEqual(self.S.BACKENDS["codex"].read_live(), replacement)
        self.assertEqual(self.fixture.restarts, 0)

    def test_failed_application_has_backoff_and_never_reports_success(self):
        self.fixture.fail_restart = True
        result = self.S.auto_change_step("codex")
        self.assertEqual(result["state"], "error")
        attempts = self.fixture.restarts
        self.S.auto_change_step("codex")
        self.assertEqual(self.fixture.restarts, attempts)
        self.assertNotEqual(self.S.active_profile("codex")["id"], self.fixture.profiles[1]["id"])

    def test_missing_registered_current_account_cannot_be_automatically_saved(self):
        from tests.test_account_records import login
        self.S.BACKENDS["codex"].write_live(login("unsaved", "unsaved", "unsaved"))
        before = len(self.S.list_profiles("codex"))
        self.assertEqual(self.S.auto_change_step("codex")["state"], "unregistered")
        self.assertEqual(len(self.S.list_profiles("codex")), before)
        self.assertEqual(self.fixture.restarts, 0)

    def test_different_codex_home_cannot_receive_an_old_scope_decision(self):
        self.S.BACKENDS['codex'].home = str(Path(self.fixture.temp.name, 'different home'))
        self.assertEqual(self.S.auto_change_step('codex')['state'], 'error')
        self.assertEqual(self.fixture.restarts, 0)

    def test_turning_force_off_after_writing_auth_restores_previous_login_without_restart(self):
        self.S.save_auto_change_settings(True, 10, True)
        before = self.S.BACKENDS['codex'].read_live()
        write = self.S.BACKENDS['codex'].write_live
        def change_after_write(payload):
            write(payload)
            self.S.save_auto_change_settings(False, 10, False)
        self.S.BACKENDS['codex'].write_live = change_after_write
        self.assertEqual(self.S.auto_change_step('codex')['state'], 'error')
        self.assertEqual(self.S.BACKENDS['codex'].read_live(), before)
        self.assertEqual(self.fixture.restarts, 0)

    def test_disabling_after_auth_write_also_rolls_back_when_daemon_is_absent(self):
        self.fixture.running = False
        before = self.S.BACKENDS['codex'].read_live()
        write = self.S.BACKENDS['codex'].write_live
        def disable_after_write(payload):
            write(payload)
            self.S.save_auto_change_settings(False, 10, False)
        self.S.BACKENDS['codex'].write_live = disable_after_write
        self.assertEqual(self.S.auto_change_step('codex')['state'], 'error')
        self.assertEqual(self.S.BACKENDS['codex'].read_live(), before)
        self.assertEqual(self.fixture.restarts, 0)

    def test_manual_change_clears_an_error_backoff_for_a_previous_account(self):
        self.fixture.fail_restart = True
        self.S.auto_change_step('codex')
        self.S.BACKENDS['codex'].write_live(self.fixture.profiles[2]['payload'])
        self.assertEqual(self.S.auto_change_step('codex')['state'], 'healthy')

    def test_repeated_identical_failure_does_not_notify_on_every_retry(self):
        def refuse(*args):
            raise self.S.SwitchError('refresh_token_invalidated; sign in again')
        self.S.proven_payload = refuse
        self.S.auto_change_step('codex')
        later = self.now + self.S.USAGE_TTL_S + 1
        for row in self.rows:
            row['at'] = later
        with patch.object(self.S.time, 'time', return_value=later):
            self.assertEqual(self.S.auto_change_step('codex')['state'], 'error')
        self.assertEqual(len(self.notices), 1)
