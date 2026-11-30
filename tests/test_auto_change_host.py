"""Herdr-owned monitor lifecycle, isolated config and no provider requests."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which("herdr"), "Herdr is not installed")
class AutoChangeHost(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hub-auto-host-")
        self.base = Path(self.temp.name)
        self.source = self.base / "plugin"
        self.source.mkdir()
        shutil.copy2(ROOT / 'switcher.py', self.source / 'switcher.py')
        (self.source / 'herdr-plugin.toml').write_text('''
id = "fixture.account-hub-auto"
name = "Auto fixture"
version = "0.1.0"
min_herdr_version = "0.8.0"
platforms = ["linux", "macos"]
[[startup]]
command = ["python3", "fixture.py", "auto-start"]
[[actions]]
id = "auto-monitor"
title = "Auto fixture monitor"
contexts = []
command = ["python3", "fixture.py", "auto-monitor"]
''')
        (self.source / 'fixture.py').write_text('''
import importlib.util
from pathlib import Path
spec = importlib.util.spec_from_file_location('auto_fixture', Path(__file__).with_name('switcher.py'))
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)
def forbidden(*args, **kwargs):
    raise AssertionError('provider requests are forbidden in the lifecycle fixture')
S._http_json = S._post_json = forbidden
raise SystemExit(S.main())
''')
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('HERDR_')}
        self.env.update(ACCOUNT_HUB_STATE_DIR=str(self.base / 'state'),
                        ACCOUNT_HUB_CONFIG_DIR=str(self.base / 'config'),
                        CODEX_HOME=str(self.base / 'codex'),
                        CLAUDE_CONFIG_DIR=str(self.base / 'claude'),
                        XDG_CONFIG_HOME=str(self.base / 'xdg-config'),
                        XDG_STATE_HOME=str(self.base / 'xdg-state'),
                        XDG_DATA_HOME=str(self.base / 'xdg-data'),
                        HERDR_CONFIG_PATH=str(self.base / 'herdr.toml'))
        self.herdr = shutil.which('herdr')
        self.session = 'auto-fixture-' + uuid.uuid4().hex[:10]
        self.server = None
        self.worker = None
        with patch.dict(os.environ, self.env, clear=True):
            spec = importlib.util.spec_from_file_location('fixture_settings', self.source / 'switcher.py')
            self.S = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.S)
        self.S.save_auto_change_settings(True, 10, False)
        self.cli('plugin', 'link', str(self.source / 'herdr-plugin.toml'), '--enabled')
        self.server = subprocess.Popen([self.herdr, '--session', self.session, 'server'], env=self.env,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def cli(self, *args):
        result = subprocess.run([self.herdr, '--session', self.session, *args],
                                env=self.env, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout.strip() else None

    def wait_for(self, predicate, message):
        until = time.monotonic() + 15
        while time.monotonic() < until:
            if predicate():
                return
            time.sleep(.1)
        self.fail(message)

    def state(self):
        try:
            return json.loads(Path(self.S.AUTO_STATE).read_text())
        except (FileNotFoundError, ValueError):
            return {}

    def monitor_started(self):
        state = self.state()
        if state.get('worker', {}).get('running'):
            self.worker = state['worker']['pid']
            return True
        return False

    def tearDown(self):
        if self.server is not None:
            self.server.terminate()
            try:
                self.server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.server.kill()
                self.server.wait()
        if hasattr(self, 'S'):
            self.S.save_auto_change_settings(False, 10, False)
        if self.worker:
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                try:
                    os.kill(self.worker, 0)
                except ProcessLookupError:
                    break
                time.sleep(.1)
        self.temp.cleanup()

    def test_startup_launches_one_registered_monitor_and_disable_stops_it(self):
        self.wait_for(self.monitor_started, 'Startup did not launch the registered monitor')
        self.assertEqual(self.state()['worker']['version'], '0.1.0')
        self.assertEqual(self.state()['worker']['current_usage_interval_s'], 15)
        original = self.worker
        self.cli('plugin', 'action', 'invoke', 'fixture.account-hub-auto.auto-monitor')
        time.sleep(.3)
        self.assertEqual(self.state()['worker']['pid'], original)
        self.cli('plugin', 'disable', 'fixture.account-hub-auto')
        self.wait_for(lambda: self.state().get('worker', {}).get('running') is False,
                      'Disabling the plugin left its monitor running')

    def test_setting_off_is_observed_after_launcher_has_exited(self):
        self.wait_for(self.monitor_started, 'Monitor did not outlive its one-shot startup hook')
        self.S.save_auto_change_settings(False, 10, False)
        self.wait_for(lambda: self.state().get('worker', {}).get('running') is False,
                      'The monitor ignored the saved off setting')

    def test_server_exit_stops_monitor_without_starting_another_server(self):
        self.wait_for(self.monitor_started, 'Monitor did not start')
        self.server.terminate()
        self.server.wait(timeout=10)
        self.wait_for(lambda: self.state().get('worker', {}).get('running') is False,
                      'The monitor survived its owning Herdr server')

    def test_new_checkout_takes_over_without_leaving_the_old_monitor_running(self):
        self.wait_for(self.monitor_started, 'Monitor did not start')
        original = self.worker
        updated = self.base / 'updated plugin'
        shutil.copytree(self.source, updated)
        self.cli('plugin', 'link', str(updated / 'herdr-plugin.toml'), '--enabled')
        self.wait_for(lambda: self.monitor_started() and self.worker != original,
                      'An updated checkout did not replace the old monitor')
        self.assertEqual(self.state()['worker']['root'], str(updated))

    def test_enabled_settings_resume_after_a_server_restart(self):
        self.wait_for(self.monitor_started, 'Monitor did not start')
        original = self.worker
        self.server.terminate()
        self.server.wait(timeout=10)
        self.server = subprocess.Popen([self.herdr, '--session', self.session, 'server'], env=self.env,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.wait_for(lambda: self.monitor_started() and self.worker != original,
                      'Enabled auto change did not resume after server restart')

    def test_custom_storage_scope_restarts_worker_without_using_server_defaults(self):
        self.wait_for(self.monitor_started, 'Monitor did not start')
        original = self.worker
        home = str(self.base / 'custom Codex home')
        self.S.BACKENDS['codex'].home = home
        self.S.save_auto_change_settings(True, 10, False)
        self.wait_for(lambda: self.monitor_started() and self.worker != original,
                      'The worker did not pick up the newly configured Codex home')
        self.assertEqual(self.state()['worker']['scope']['codex_home'], home)
