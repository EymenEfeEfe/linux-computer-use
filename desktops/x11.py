"""X11: Cinnamon, Xfce, MATE, LXQt, i3, older GNOME and KDE, and everything else that runs on an X server."""
import json
import os

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib  # noqa: E402
from Xlib import X, Xatom, Xutil, display, error  # noqa: E402
from Xlib.ext import randr, xtest  # noqa: E402
from Xlib.protocol import event  # noqa: E402

from .base import Desktop, Hands, Refused, View, Window, bindings, keysym_named, keysym_of, run  # noqa: E402

BUTTONS = {1: 1, 2: 3, 3: 2}


class X11(Hands, Desktop):
    name = "X11"

    def __init__(self):
        Hands.__init__(self)
        try:
            self.x = display.Display()
        except (error.DisplayError, OSError) as e:
            raise Refused(f"No X server: {e}")
        self.root = self.x.screen().root
        if not self.x.has_extension("XTEST"):
            raise Refused("The X server has no XTEST extension.")
        self.borrowed = []

    # --- windows ---------------------------------------------------------------------------------------------------------

    def value(self, window, name, kind=X.AnyPropertyType):
        found = window.get_full_property(self.x.intern_atom(name), kind)
        return found.value if found else None

    def number(self, window, name):
        value = self.value(window, name)
        return value[0] if value is not None and len(value) else None

    def text(self, value):
        return value.decode(errors="replace") if isinstance(value, bytes) else str(value or "")

    def describe(self, number, desktop):
        w = self.x.create_resource_object("window", number)
        shape, spot = w.get_geometry(), w.translate_coords(self.root, 0, 0)
        left, right, top, bottom = self.value(w, "_NET_FRAME_EXTENTS") or (0, 0, 0, 0)
        kinds = self.value(w, "_NET_WM_WINDOW_TYPE") or ()
        states = self.value(w, "_NET_WM_STATE") or ()
        place = self.number(w, "_NET_WM_DESKTOP")
        everywhere = place in (None, 0xFFFFFFFF)
        names = tuple(dict.fromkeys(reversed(w.get_wm_class() or ()))) or ("unknown",)
        # translate_coords answers with the way from the root to the window, so the signs are turned
        return Window(str(number), names, self.text(self.value(w, "_NET_WM_NAME") or w.get_wm_name()), "all desktops" if everywhere else f"desktop {place + 1}",
                      (-spot.x - left, -spot.y - top, shape.width + left + right, shape.height + top + bottom),
                      w.get_attributes().map_state == X.IsViewable and self.x.intern_atom("_NET_WM_STATE_HIDDEN") not in states and (everywhere or place == desktop),
                      not {self.x.intern_atom(f"_NET_WM_WINDOW_TYPE_{k}") for k in ("DOCK", "DESKTOP")} & set(kinds))

    def windows(self):
        numbers = self.value(self.root, "_NET_CLIENT_LIST_STACKING")
        if numbers is None:
            numbers = self.value(self.root, "_NET_CLIENT_LIST")
        if numbers is None:
            raise Refused("The window manager does not say which windows there are.")
        desktop, found = self.number(self.root, "_NET_CURRENT_DESKTOP"), []
        for number in reversed(numbers):
            try:
                found.append(self.describe(number, desktop))
            except (error.BadWindow, error.BadDrawable, error.BadMatch):
                pass  # just closed
        return found

    def focused(self):
        number = self.number(self.root, "_NET_ACTIVE_WINDOW")
        try:
            return self.describe(number, None) if number else None
        except (error.BadWindow, error.BadDrawable, error.BadMatch):
            return None

    def focus(self, window):
        w = self.x.create_resource_object("window", int(window.id))
        for target, name, data in ((self.root, "_NET_CURRENT_DESKTOP", self.number(w, "_NET_WM_DESKTOP")), (w, "_NET_ACTIVE_WINDOW", 2)):
            if data not in (None, 0xFFFFFFFF):
                message = event.ClientMessage(window=target, client_type=self.x.intern_atom(name), data=(32, [data, X.CurrentTime, 0, 0, 0]))
                self.root.send_event(message, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
        self.x.flush()

    def shortcuts(self):
        if not os.environ.get("I3SOCK") and not self.value(self.root, "I3_SOCKET_PATH"):
            return set()
        done = run("i3-msg", "-t", "get_config", text=True)
        if done.returncode:
            raise Refused("i3 did not say which shortcuts are taken.")
        return bindings(json.loads(done.stdout).get("config", ""))

    # --- picture ---------------------------------------------------------------------------------------------------------

    def cursor(self):
        spot = self.root.query_pointer()
        return spot.root_x, spot.root_y

    def view(self):
        px, py = self.cursor()
        whole = self.root.get_geometry()
        if self.x.has_extension("RANDR"):
            version = randr.query_version(self.x)
            if (version.major_version, version.minor_version) >= (1, 5):
                for m in self.root.xrandr_get_monitors().monitors:
                    if m.x <= px < m.x + m.width_in_pixels and m.y <= py < m.y + m.height_in_pixels:
                        return View(m.x, m.y, min(m.width_in_pixels, whole.width - m.x), min(m.height_in_pixels, whole.height - m.y))
        return View(0, 0, whole.width, whole.height)

    def picture(self, view, box, scale):
        x, y, w, h = map(round, box)
        w, h = max(1, w), max(1, h)
        shot = self.root.get_image(x, y, w, h, X.ZPixmap, 0xFFFFFFFF)
        if shot.depth not in (24, 32):
            raise Refused(f"Screens with {shot.depth} bits of colour are not supported.")
        raw, rgb = bytes(shot.data), bytearray(w * h * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = raw[2::4], raw[1::4], raw[0::4]
        pixels = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(rgb)), GdkPixbuf.Colorspace.RGB, False, 8, w, h, w * 3)
        if scale < 1:
            pixels = pixels.scale_simple(max(1, round(w * scale)), max(1, round(h * scale)), GdkPixbuf.InterpType.BILINEAR)
        return bytes(pixels.save_to_bufferv("jpeg", ["quality"], ["82"])[1])

    # --- input -----------------------------------------------------------------------------------------------------------

    def flush(self):
        self.x.sync()

    def move_to(self, x, y):
        xtest.fake_input(self.x, X.MotionNotify, x=round(x), y=round(y))

    def button(self, button, down):
        xtest.fake_input(self.x, X.ButtonPress if down else X.ButtonRelease, BUTTONS[button])

    def wheel(self, right, down):
        number = {(0, -1): 4, (0, 1): 5, (-1, 0): 6, (1, 0): 7}[right, down]
        xtest.fake_input(self.x, X.ButtonPress, number)
        xtest.fake_input(self.x, X.ButtonRelease, number)

    def find_key(self, name):
        code = self.x.keysym_to_keycode(keysym_named(name))
        if not code:
            raise Refused(f"This keyboard layout has no key for {name}.")
        return code

    def key(self, key, down):
        xtest.fake_input(self.x, X.KeyPress if down else X.KeyRelease, key)

    def write(self, text):
        """Puts the characters on keys that nobody uses, so that the layout of the user does not matter. Gives the keys back afterwards."""
        first, last = self.x.display.info.min_keycode, self.x.display.info.max_keycode
        table = self.x.get_keyboard_mapping(first, last - first + 1)
        wide = len(table[0])
        free = [first + i for i, row in enumerate(table) if not any(row)]
        if not free:
            raise Refused("The keyboard has no free key to type with.")
        enter, tab = self.find_key("enter"), self.find_key("tab")
        try:
            while text:
                chars, end = {}, 0
                for c in text:
                    if c not in "\r\n\t" and c not in chars:
                        if len(chars) == min(len(free), 60):
                            break
                        chars[c] = free[len(chars)]
                    end += 1
                for c, code in chars.items():
                    self.x.change_keyboard_mapping(code, [[keysym_of(c)] * wide])
                self.borrowed = list(chars.values())
                self.rest(120)  # programs need a moment for new keys
                for c in text[:end]:
                    self.tap(enter if c in "\r\n" else tab if c == "\t" else chars[c])
                self.rest(120)  # and to read what was typed before the keys change again
                text = text[end:]
        finally:
            for code in self.borrowed:
                self.x.change_keyboard_mapping(code, [[0] * wide])
            self.borrowed = []
            self.x.sync()
