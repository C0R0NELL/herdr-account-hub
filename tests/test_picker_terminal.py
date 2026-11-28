"""Native ncurses regressions; isolated credentials and HTTP fixtures only."""
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
PRELUDE = '''
import curses, fcntl, json, os, signal, struct, sys, termios
from pathlib import Path
from tests.test_usage_picker import UsagePicker
fixture = UsagePicker()
fixture.setUp()
S = fixture.S
result = {}
def resize(rows, columns):
    fcntl.ioctl(1, termios.TIOCSWINSZ, struct.pack('HHHH', rows, columns, 0, 0))
    os.kill(os.getpid(), signal.SIGWINCH)
'''


class PickerTerminal(unittest.TestCase):
    @staticmethod
    def click(x, y):
        """SGR terminal press/release packet at 1-based coordinates."""
        return (f'\x1b[<0;{x};{y}M\x1b[<0;{x};{y}m').encode()

    def terminal(self, body, keys=b""):
        with tempfile.TemporaryDirectory(prefix="hub-native-picker-") as directory:
            path = Path(directory, "result.json")
            script = PRELUDE + "\ntry:\n" + "\n".join(
                "    " + line for line in body.splitlines()) + '''
finally:
    fixture.tearDown()
Path(sys.argv[1]).write_text(json.dumps(result))
'''
            master, slave = pty.openpty()
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 18, 140, 0, 0))
            child = subprocess.Popen([sys.executable, "-B", "-c", script, str(path)],
                cwd=ROOT, env=dict(os.environ, TERM="xterm-256color"),
                stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
            os.close(slave)
            wire = bytearray()
            try:
                pending = list(keys) if isinstance(keys, list) else []
                if keys and not pending:
                    os.write(master, keys)
                deadline = time.monotonic() + 8
                while child.poll() is None and time.monotonic() < deadline:
                    if select.select([master], [], [], .05)[0]:
                        try:
                            wire.extend(os.read(master, 65536))
                        except OSError:
                            break
                        while pending and pending[0][0] in wire:
                            _, packet = pending.pop(0)
                            os.write(master, packet)
                child.wait(timeout=2)
                while select.select([master], [], [], 0)[0]:
                    try:
                        wire.extend(os.read(master, 65536))
                    except OSError:
                        break
                self.assertEqual(child.returncode, 0, bytes(wire[-1500:]))
                return json.loads(path.read_text()), bytes(wire)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait()
                os.close(master)

    def test_footer_uses_current_terminal_size_after_a_blocking_operation(self):
        result, wire = self.terminal('''
def run(screen):
    curses.curs_set(0)
    S._usage_pairs(curses)
    S._picker_footer(screen, 'Before operation')
    resize(14, 80)
    sys.stdout.write('\x1b]999;after-resize\x07')
    sys.stdout.flush()
    S._picker_footer(screen, 'After operation')
    result['size'] = screen.getmaxyx()
curses.wrapper(run)
''')
        self.assertEqual(result["size"], [14, 80])
        after_resize = wire.split(b"\x1b]999;after-resize\x07")[1]
        positions = re.findall(rb"\x1b\[(\d+);(\d+)H", after_resize)
        self.assertTrue(positions, "Expected actual terminal painting")
        self.assertTrue(all(1 <= int(y) <= 14 and 1 <= int(x) <= 80
                            for y, x in positions), positions)

    def test_auto_change_modal_saves_with_native_mouse_confirmation(self):
        result, wire = self.terminal('''
S.cmd_auto_start = lambda argv: 0
native = S._modal_input
events = iter((ord(' '), curses.KEY_DOWN, ord('2'), ord('0'), 'click'))
def read(win, row, hint='enter | esc', **kwargs):
    event = next(events)
    if event == 'click':
        y, x = win.getbegyx()
        curses.ungetmouse(0, x + 2, y + row, 0, curses.BUTTON1_CLICKED)
    else:
        curses.ungetch(event)
    return native(win, row, hint, **kwargs)
S._modal_input = read
def run(screen):
    curses.curs_set(0)
    curses.mousemask(curses.BUTTON1_CLICKED)
    result['message'] = S._auto_change_modal(screen)
    result['settings'] = S.auto_change_settings()
curses.wrapper(run)
''')
        self.assertTrue(result['settings']['enabled'])
        self.assertEqual(result['settings']['threshold'], 20)
        self.assertFalse(result['settings']['ignore_temp_chats'])
        self.assertIn('Codex', result['message'])
        self.assertIn(b'Ignore temp chats', wire)

    def test_native_temporary_chat_list_scrolls_and_dismisses_with_escape(self):
        result, _ = self.terminal('''
error = S.TemporaryChatsError([
    {'id': f'{number:08d}-0000-4000-8000-000000000001',
     'name': f'Draft {number}', 'cwd': '/work/project'} for number in range(1, 21)])
native_input = S._modal_input
def read(win, hint_row, hint='enter | esc', **kwargs):
    result.setdefault('frames', []).append([
        win.instr(row, 0).decode() for row in range(win.getmaxyx()[0])])
    return native_input(win, hint_row, hint, **kwargs)
S._modal_input = read
def run(screen):
    curses.curs_set(0)
    resize(12, 80)
    result['confirmed'] = S._temporary_chats_notice(screen, error)
    result['returned'] = True
curses.wrapper(run)
''', keys=[(b'Temporary Codex chats', b'j' * 30 + b'\x1b')])
        self.assertTrue(result["returned"])
        self.assertFalse(result["confirmed"])
        text = " ".join(line for frame in result["frames"] for line in frame)
        self.assertIn("[1] project: Draft 1", text)
        self.assertIn("[20] project: Draft 20", text)
        self.assertIn("Unsaved content will be lost.", text)

    def test_native_temporary_chat_notice_waits_for_resize_before_allowing_force(self):
        result, wire = self.terminal('''
error = S.TemporaryChatsError([
    {'id': '00000001-0000-4000-8000-000000000001',
     'name': 'Draft', 'cwd': '/work/project'}])
class Screen:
    def __init__(self, real):
        self.real = real
    def __getattr__(self, key):
        return getattr(self.real, key)
    def getch(self):
        ch = self.real.getch()
        result.setdefault('waiting_keys', []).append(ch)
        if ch == ord('r'):
            resize(12, 80)
            return curses.KEY_RESIZE
        return ch
def run(screen):
    curses.curs_set(0)
    resize(6, 80)
    result['confirmed'] = S._temporary_chats_notice(Screen(screen), error)
curses.wrapper(run)
''', keys=[(b'Enlarge pane', b'f\rr'), (b'Temporary Codex chats', b'f')])
        self.assertTrue(result["confirmed"])
        self.assertIn(ord("f"), result["waiting_keys"])
        self.assertIn(ord("r"), result["waiting_keys"])
        self.assertIn(b'Unsaved content will be lost.', wire)

    def test_picker_rebuilds_at_current_size_after_switching(self):
        result, wire = self.terminal('''
native_wrapper = curses.wrapper
class Screen:
    def __init__(self, real):
        self.real = real
        self.events = iter((10, ord('q')))
    def __getattr__(self, key):
        return getattr(self.real, key)
    def getch(self):
        result.setdefault('frames', []).append(self.real.getmaxyx())
        result['bottom'] = self.real.instr(self.real.getmaxyx()[0] - 1, 0).decode()
        return next(self.events)
def wrapper(run):
    return native_wrapper(lambda real: run(Screen(real)))
curses.wrapper = wrapper
def switch(kind, uuid):
    resize(14, 80)
    return 'Fixture switched'
S.switch = switch
S.cmd_ui([])
''', keys=b"\n")
        self.assertEqual(result["frames"], [[18, 140], [14, 80]])
        self.assertIn("Coffe <3", result["bottom"])

    def test_switch_return_repaints_unchanged_rows_after_external_screen_changes(self):
        result, wire = self.terminal('''
native_wrapper = curses.wrapper
class Screen:
    def __init__(self, real):
        self.real = real
        self.events = iter((10, ord('q')))
    def __getattr__(self, key):
        return getattr(self.real, key)
    def getch(self):
        return next(self.events)
curses.wrapper = lambda run: native_wrapper(lambda real: run(Screen(real)))
def switch(kind, uuid):
    sys.stdout.write('\x1b[2J\x1b[H\x1b]999;external-change\x07')
    sys.stdout.flush()
    return 'Fixture switched'
S.switch = switch
S.cmd_ui([])
''', keys=b"\n")
        after_switch = wire.split(b"\x1b]999;external-change\x07")[1]
        for name in (b"5 accounts", b"Alpha", b"Bravo", b"Charlie", b"Delta", b"Echo"):
            self.assertIn(name, after_switch)

    def test_raw_hyperlink_is_not_emitted_at_outdated_coordinates(self):
        result, wire = self.terminal('''
def run(screen):
    resize(14, 80)
    sys.stdout.write('\x1b]999;guard\x07')
    sys.stdout.flush()
    S._emit_donate_link(17, 131)
curses.wrapper(run)
''')
        after_resize = wire.split(b"\x1b]999;guard\x07")[1]
        self.assertNotIn(b"Coffe", after_resize)
        self.assertNotIn(b"\x1b]8;;https://", after_resize)

    def test_native_mouse_clicks_confirm_and_cancel_centered_modals(self):
        for column, confirmed in ((48, True), (56, False)):
            with self.subTest(confirmed=confirmed):
                result, wire = self.terminal('''
def run(screen):
    curses.curs_set(0)
    curses.mousemask(curses.BUTTON1_CLICKED)
    result['confirmed'] = S._confirm(screen, 'Use reset', 'Use a reset for Bravo ?',
                                     'Expires: 2099-10-22 19:09 UTC')
curses.wrapper(run)
''', keys=self.click(2, 2) + self.click(column, 12))
                self.assertEqual(result['confirmed'], confirmed)
                self.assertIn(b'Use a reset for Bravo', wire)

    def test_native_mouse_switches_from_usage_column_and_clicks_modal_enter(self):
        result, wire = self.terminal('''
def switch(kind, uuid):
    result['switched'] = [kind, uuid]
    return 'Fixture switched'
S.switch = switch
S.cmd_ui([])
result['expected'] = ['codex', fixture.profiles[1]['id']]
''', keys=[(b'Coffe', self.click(26, 7)),
           (b'Switch to Bravo', self.click(48, 12)), (b'Fixture switched', b'q')])
        self.assertEqual(result.get('switched'), result['expected'], wire[-3000:])
        self.assertIn(b'Switch to Bravo', wire)


if __name__ == "__main__":
    unittest.main()
