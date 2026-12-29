"""What every desktop has in common. A desktop answers questions about the screen and carries out steps on it."""
import os
import re
import subprocess
import time
from dataclasses import dataclass

NAME = "linux-computer-use"
RUN = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
DATA = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), NAME)
CONFIG = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), NAME, "config.toml")
STOP = os.path.join(RUN, NAME + ".stop")

BUTTONS = {1: 0x110, 2: 0x111, 3: 0x112}  # left, right, middle as evdev knows them
# Other names for keys, so that every shortcut has one spelling.
ALIASES = {"control": "ctrl", "win": "super", "meta": "super", "logo": "super", "mod4": "super", "mod1": "alt",
           "esc": "escape", "return": "enter", "del": "delete", "prior": "pageup", "next": "pagedown"}


class Refused(Exception):
    """Something the agent has to be told instead of a result."""


@dataclass
class Window:
    id: str
    names: tuple  # every name the program goes by; the first one is shown
    title: str
    place: str = ""  # its workspace
    box: tuple | None = None  # x, y, width, height on the desktop, title bar included
    visible: bool = True
    listed: bool = True  # False: a panel or the wallpaper


@dataclass
class View:
    """The monitor in use, in desktop coordinates."""
    x: float
    y: float
    w: float
    h: float
    output: object = None


def run(*command, seconds=20, **more):
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=seconds, **more)
    except FileNotFoundError:
        raise Refused(f"The program {command[0]} is not installed. Tell the user.")
    except subprocess.TimeoutExpired:
        raise Refused(f"{command[0]} did not answer.")


def shortcut(key):
    """One spelling for each shortcut: modifiers in order, the key last."""
    parts = [ALIASES.get(p, p) for p in key.strip().lower().replace(" ", "").split("+")]
    return "+".join(sorted(set(parts[:-1])) + parts[-1:])


def stopped():
    return os.path.exists(STOP)


LOCKERS = {"swaylock", "gtklock", "waylock", "hyprlock", "i3lock", "xsecurelock", "slock", "xtrlock", "physlock", "kscreenlocker_g"}
SAVERS = ("org.gnome.ScreenSaver", "org.freedesktop.ScreenSaver", "org.cinnamon.ScreenSaver", "org.mate.ScreenSaver", "org.xfce.ScreenSaver")


class Desktop:
    name = "desktop"
    knows_windows = True  # False: nobody can say what is under the pointer, so terminals and password windows are not fenced

    def locked(self):
        """Lockers announce themselves in different ways. Any of them counts."""
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                if os.stat(f"/proc/{pid}").st_uid == os.getuid():
                    with open(f"/proc/{pid}/comm") as f:
                        if f.read().strip() in LOCKERS:
                            return True
            except OSError:
                pass
        for service in SAVERS:
            done = run("busctl", "--user", "--auto-start=no", "--timeout=2", "call", service, "/" + service.replace(".", "/"), service, "GetActive", text=True)
            if done.stdout.strip() == "b true":
                return True
        return run("loginctl", "show-session", "auto", "-p", "LockedHint", "--value", text=True).stdout.strip() == "yes"

    def modal(self):
        """A dialog of the desktop itself is open, such as one that asks for a password."""
        return False

    def view(self):
        raise NotImplementedError

    def picture(self, view, box, scale):
        """JPEG of a part of the desktop."""
        raise NotImplementedError

    def picture_of(self, window):
        """JPEG of one window, even when others cover it."""
        raise Refused("This desktop cannot show a single window. Use focus_window, then a full screenshot.")

    def windows(self):
        """The one on top first."""
        return []

    def focused(self):
        return None

    def focus(self, window):
        raise Refused("This desktop does not let programs switch windows. Use a click or alt+tab.")

    def shortcuts(self):
        """What the user has bound, spelled as shortcut() does."""
        return set()

    def cursor(self):
        """Where the pointer is, if the desktop says so."""
        return None

    def launch(self, app):
        subprocess.Popen(["gtk-launch", app], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    def notify(self, text):
        try:
            subprocess.Popen(["notify-send", "-a", "Computer use", "-t", "6000", text], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def perform(self, steps):
        """Steps are ("move", x, y), ("down", button), ("up", button), ("wheel", right, down), ("rest", ms), ("key", "ctrl+l"), ("text", "...")."""
        raise NotImplementedError


class Hands:
    """For desktops that take one event at a time. Never leaves anything pressed, not even when it is stopped halfway."""

    def __init__(self):
        self.held_buttons, self.held_keys = [], []

    # A desktop fills these in.
    def move_to(self, x, y): raise NotImplementedError
    def button(self, button, down): raise NotImplementedError
    def wheel(self, right, down): raise NotImplementedError
    def key(self, key, down): raise NotImplementedError
    def find_key(self, name): raise NotImplementedError
    def write(self, text): raise NotImplementedError
    def flush(self): pass

    def rest(self, ms):
        self.flush()
        end = time.monotonic() + ms / 1000
        while True:
            if stopped():
                raise Refused("Stopped.")
            left = end - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(left, .02))

    def press(self, key):
        self.held_keys.append(key)
        self.key(key, True)

    def let_go(self, key):
        self.key(key, False)
        self.held_keys.remove(key)

    def tap(self, key, held=()):
        for k in (*held, key):
            self.press(k)
        self.rest(8)
        for k in (key, *reversed(held)):
            self.let_go(k)
        self.rest(6)

    def perform(self, steps):
        try:
            for what, *more in steps:
                if what == "move":
                    self.move_to(*more)
                elif what in ("down", "up"):
                    if what == "down":
                        self.held_buttons.append(more[0])
                    self.button(more[0], what == "down")
                    if what == "up":
                        self.held_buttons.remove(more[0])
                elif what == "wheel":
                    for steps_, one in ((more[0], (1, 0)), (more[1], (0, 1))):
                        for _ in range(abs(steps_)):
                            self.wheel(*(n if steps_ > 0 else -n for n in one))
                            self.rest(12)
                elif what == "rest":
                    self.rest(more[0])
                elif what == "key":
                    *held, last = shortcut(more[0]).split("+")
                    self.tap(self.find_key(last), [self.find_key(k) for k in held])
                elif what == "text":
                    self.write(more[0])
            self.rest(40)
        finally:
            for b in reversed(self.held_buttons):
                self.button(b, False)
            for k in reversed(self.held_keys):
                self.key(k, False)
            self.held_buttons, self.held_keys = [], []
            self.flush()


KEYSYMS = {"enter": 0xFF0D, "tab": 0xFF09, "escape": 0xFF1B, "backspace": 0xFF08, "delete": 0xFFFF, "insert": 0xFF63, "home": 0xFF50,
           "left": 0xFF51, "up": 0xFF52, "right": 0xFF53, "down": 0xFF54, "pageup": 0xFF55, "pagedown": 0xFF56, "end": 0xFF57,
           "menu": 0xFF67, "print": 0xFF61, "pause": 0xFF13, "space": 0x20, "plus": 0x2B, "minus": 0x2D, "comma": 0x2C, "period": 0x2E,
           "slash": 0x2F, "equal": 0x3D, "ctrl": 0xFFE3, "shift": 0xFFE1, "alt": 0xFFE9, "super": 0xFFEB}


def keysym_of(char):
    """The number X11 and Wayland use for a character."""
    if char in "\n\r":
        return 0xFF0D
    if char == "\t":
        return 0xFF09
    code = ord(char)
    return code if 0x20 <= code <= 0x7E or 0xA0 <= code <= 0xFF else 0x01000000 + code


def keysym_named(name):
    if name in KEYSYMS:
        return KEYSYMS[name]
    if re.fullmatch(r"f([1-9]|1\d|2[0-4])", name):
        return 0xFFBE + int(name[1:]) - 1
    if len(name) == 1:
        return keysym_of(name)
    raise Refused(f"There is no key called {name}.")


def bindings(text):
    """The shortcuts in a config file of Sway or i3."""
    values, found = {}, set()
    for line in text.replace("\\\n", " ").splitlines():
        words = line.split()
        if len(words) >= 3 and words[0] == "set":
            values[words[1]] = words[2]
        elif words[:1] == ["bindsym"]:
            keys = next((w for w in words[1:] if not w.startswith("--")), "")
            for name in sorted(values, key=len, reverse=True):
                keys = keys.replace(name, values[name])
            found.add(shortcut(keys))
    return found
