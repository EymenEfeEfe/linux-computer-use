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

BINDS = [{"modmask": 0, "key": "F9"}, {"modmask": 12, "key": "T"}, {"modmask": 8, "key": "Return"}, {"modmask": 64, "key": ""}]
MONITOR = {"name": "A", "focused": True, "x": 100, "y": 0, "width": 2560, "height": 1440, "scale": 1, "transform": 0}


class Fences(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.pressed = mock.Mock()
        self.window = {"address": "0x1", "class": "firefox", "initialClass": "firefox"}
        for name, value in {
            "CONFIG": os.path.join(self.folder.name, "config.toml"), "STOP": os.path.join(self.folder.name, "stop"),
            "hand": self.pressed, "after": lambda what, pause=0: what, "focused": lambda: self.window,
            "ask": lambda what: {"binds": BINDS, "locked": {"locked": False}, "monitors": [MONITOR]}[what],
        }.items():
            patch = mock.patch.object(server, name, value)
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
            self.assertTrue(server.fenced({"class": name}), name)
        for name in ("firefox", "steam", "org.gnome.Nautilus", "startpage"):
            self.assertFalse(server.fenced({"class": name}), name)
        self.assertTrue(server.fenced({"class": "renamed", "initialClass": "kitty"}))

    def test_config_adds_windows_and_keys(self):
        self.write('look_only = ["steam.*"]\nallow_keys = ["super+2", "Alt + Return"]\n')
        self.assertTrue(server.fenced({"class": "steam_app_1"}))
        self.assertTrue(server.fenced({"class": "kitty"}))
        server.press_key("win+2")
        server.press_key("alt+enter")
        self.assertEqual(self.pressed.call_count, 2)

    def test_a_broken_config_opens_nothing(self):
        for text in ("look_only = [", 'look_only = "steam"', 'lookonly = ["steam"]', 'look_only = ["("]'):
            self.write(text)
            self.refuses(server.press_key, "a")

    def test_keys_that_belong_to_the_user(self):
        for key in ("super+q", "Win+Return", "meta+escape", "f9", "ctrl+alt+t", "alt+enter", "ctrl+alt+f3", "alt+ctrl+Delete"):
            self.refuses(server.press_key, key)

    def test_the_stop_key_cannot_be_allowed(self):
        self.write('allow_keys = ["super+escape", "super+shift+escape"]')
        for key in ("super+esc", "win+shift+escape"):
            self.refuses(server.press_key, key)

    def test_ordinary_keys(self):
        server.press_key("Control+Shift+T", 2)
        self.pressed.assert_called_once_with("k", "ctrl+shift+t", "k", "ctrl+shift+t")

    def test_no_keys_or_text_for_a_terminal(self):
        self.window = {"address": "0x2", "class": "kitty"}
        self.refuses(server.press_key, "enter")
        self.refuses(server.type_text, "ls")

    def test_stop_comes_before_every_tool(self):
        open(server.STOP, "w").close()
        for name in server.TOOLS:
            given = {n: 1 for n in server.TOOLS[name][4]}
            self.refuses(server.call, name, given)

    def test_picture_to_desktop(self):
        screen = server.Screen()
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
        self.assertEqual(first["result"]["serverInfo"]["name"], "hypr-computer-use")
        self.assertEqual(len(tools["result"]["tools"]), len(server.TOOLS))
        self.assertEqual(unknown["error"]["code"], -32601)


if __name__ == "__main__":
    unittest.main()
