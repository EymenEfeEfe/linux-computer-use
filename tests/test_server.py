"""python3 -m unittest discover tests      needs no desktop: nothing here takes a picture or presses a key."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import server  # noqa: E402

from desktops import base  # noqa: E402


class Fake(base.Desktop):
    name = "a test"

    def __init__(self):
        self.window, self.perform, self.is_locked = base.Window("1", ("firefox",), "Page", box=(100, 0, 800, 600)), mock.Mock(), False

    def locked(self): return self.is_locked
    def view(self): return base.View(100, 0, 2560, 1440)
    def windows(self): return [self.window]
    def focused(self): return self.window
    def shortcuts(self): return {"f9", "alt+enter"}
    def notify(self, text): pass


class Fences(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.desktop = Fake()
        self.pressed = self.desktop.perform
        stop = os.path.join(self.folder.name, "stop")
        for where, name, value in ((server, "CONFIG", os.path.join(self.folder.name, "config.toml")), (base, "STOP", stop),
                                   (server, "desktop", self.desktop), (server, "after", lambda what, pause=0: what)):
            patch = mock.patch.object(where, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, text):
        with open(server.CONFIG, "w") as f:
            f.write(text)

    def refuses(self, work, *args, **more):
        with self.assertRaises(server.Refused):
            work(*args, **more)
        self.pressed.assert_not_called()

    def test_windows_that_are_only_looked_at(self):
        for name in ("kitty", "org.gnome.Terminal", "Alacritty", "org.keepassxc.KeePassXC", "claude-desktop", "Codex", "polkit-gnome-authentication-agent-1"):
            self.assertTrue(server.fenced(name), name)
        for name in ("firefox", "steam", "org.gnome.Nautilus", "startpage"):
            self.assertFalse(server.fenced(name), name)
        self.assertTrue(server.fenced("renamed", "kitty"))

    def test_config_adds_windows_and_keys(self):
        self.write('look_only = ["steam.*"]\nallow_keys = ["super+2", "Alt + Return"]\n')
        self.assertTrue(server.fenced("steam_app_1"))
        self.assertTrue(server.fenced("kitty"))
        server.press_key("win+2")
        server.press_key("alt+enter")
        self.assertEqual(self.pressed.call_count, 2)

    def test_a_broken_config_opens_nothing(self):
        for text in ("look_only = [", 'look_only = "steam"', 'lookonly = ["steam"]', 'look_only = ["("]', "without_fences = 1"):
            self.write(text)
            self.refuses(server.press_key, "a")

    def test_keys_that_belong_to_the_user(self):
        for key in ("super+q", "Win+Return", "meta+escape", "f9", "ctrl+alt+t", "alt+enter", "ctrl+alt+f3", "alt+ctrl+Delete", "alt+f2"):
            self.refuses(server.press_key, key)

    def test_the_stop_key_cannot_be_allowed(self):
        self.write('allow_keys = ["super+escape", "super+shift+escape"]')
        for key in ("super+esc", "win+shift+escape"):
            self.refuses(server.press_key, key)

    def test_ordinary_keys(self):
        server.press_key("Control+Shift+T", 2)
        self.pressed.assert_called_once_with((("key", "ctrl+shift+t"),) * 2)

    def test_no_keys_or_text_for_a_terminal(self):
        self.desktop.window = base.Window("2", ("kitty",), "", box=(100, 0, 800, 600))
        self.refuses(server.press_key, "enter")
        self.refuses(server.type_text, "ls")
        self.refuses(server.click, 5, 5)
        self.refuses(server.drag, 1200, 700, 5, 5)

    def test_acting_needs_to_know_the_windows(self):
        self.desktop.knows_windows = False
        self.refuses(server.call, "press_key", {"key": "a"})
        self.write("without_fences = true")
        server.call("press_key", {"key": "a"})
        self.pressed.assert_called_once()

    def test_nothing_while_locked_or_in_a_dialog_of_the_desktop(self):
        self.desktop.is_locked = True
        self.refuses(server.call, "press_key", {"key": "a"})
        self.desktop.is_locked, self.desktop.modal = False, lambda: True
        self.refuses(server.call, "press_key", {"key": "a"})

    def test_shortcuts_of_sway_and_i3(self):
        text = "set $mod Mod4\nset $alt Mod1\nbindsym $mod+Shift+q kill\nbindsym --locked $alt+Return exec foot\n"
        self.assertEqual(base.bindings(text), {"shift+super+q", "alt+enter"})

    def test_stop_comes_before_every_tool(self):
        open(base.STOP, "w").close()
        for name in server.TOOLS:
            given = {n: 1 for n in server.TOOLS[name][4]}
            self.refuses(server.call, name, given)

    def test_picture_to_desktop(self):
        screen = server.Picture()
        self.assertEqual(screen.point(0, 0), (100, 0))
        self.assertEqual(screen.point(640, 360), (1380, 720))
        self.assertEqual(screen.point(1280, 720), (2659, 1439))
        for x, y in ((-1, 0), (1281, 0), (0, 721), (float("nan"), 0)):
            self.refuses(screen.point, x, y)


class Protocol(unittest.TestCase):
    def test_conversation(self):
        asked = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"}, "nonsense",
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 3, "method": "other"},
        ]
        text = "\n".join(a if isinstance(a, str) else json.dumps(a) for a in asked)
        done = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "server.py")], input=text, capture_output=True, text=True, timeout=10)
        first, tools, unknown = map(json.loads, done.stdout.splitlines())
        self.assertEqual(first["result"]["serverInfo"]["name"], "linux-computer-use")
        self.assertEqual(len(tools["result"]["tools"]), len(server.TOOLS))
        self.assertEqual(unknown["error"]["code"], -32601)


if __name__ == "__main__":
    unittest.main()
